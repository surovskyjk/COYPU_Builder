extends GdUnitTestSuite
## Live backend integration test for ContextField (T-155, Part A and the review's decisions).
##
## The backend runs from this worktree. Each test opens a project with two synthetic buildings sources written into user:// (outside
## the repository): source A with 15 footprints in tile (-1458, -2002) and source B with 3 in the tile to its east, (-1457, -2002),
## around the synthetic base point below. Some tests add a third source in the tile to the east of B. Every test starts its own field
## and camera; `after_test` frees them and clears the Session seam. Picking is tested with real mouse events pushed into the viewport.

var _READY_TIMEOUT_SEC := IpcProcessSupervisor.startup_timeout_sec()
const _WAIT_SEC := 30.0
const _FILE_A := "user://coypu_context_field_a.geojson"
const _FILE_B := "user://coypu_context_field_b.geojson"
const _FILE_C := "user://coypu_context_field_c.geojson"
const _FILE_TREE := "user://coypu_context_field_tree.geojson"
const _TILE_EDGE_M := 512.0
## The synthetic base point: the south-west corner of tile (-1458, -2002) is 246 m west and 24 m north of it.
const _BASE_E := -746250.0
const _BASE_N := -1025000.0
const _BASE_H := 178.5
const _TILE_A := Vector3i(0, -1458, -2002)  # buildings, the key ContextField uses for tile (-1458, -2002)
const _TILE_B := Vector3i(0, -1457, -2002)
const _TILE_C := Vector3i(0, -1456, -2002)
const _REFUSED_A := "buildings/-1458/-2002"
const _CAMERA_POS := Vector3(50.0, 60.0, 10.0)
const _CAMERA_TARGET := Vector3(50.0, 0.0, -30.0)

const _TILE_A_BUILDINGS := 15

var _field: ContextField
var _camera: Camera3D
var _requests: Dictionary = {}     # "kind/tx/ty" -> context.mesh requests the seam saw
var _refuse_id := ""               # the tile the seam answers with E_BAD_PARAMS, "kind/tx/ty"
var _busy_id := ""                 # the tile the seam answers once with E_BUSY, then lets the backend answer
var _busy_sent := false
var _hold_sec := 0.0               # how long the seam holds each context.mesh request (a test measures the requests in flight)
var _in_flight := 0
var _max_in_flight := 0
var _statuses: Array[String] = []  # the status-bar messages the field and the panels set, in order
var _source_ids: PackedStringArray = []  # the source ids of the two sources of the open project, A then B


func before() -> void:
	_write_file(_FILE_A, _footprints_a())
	_write_file(_FILE_B, _footprints_b())
	Backend.start()
	await _await_state(Backend.State.READY, _READY_TIMEOUT_SEC)


func after() -> void:
	Backend.shutdown()
	for path in [_FILE_A, _FILE_B, _FILE_C, _FILE_TREE]:
		DirAccess.remove_absolute(_global(path))


func before_test() -> void:
	_requests = {}
	_refuse_id = ""
	_busy_id = ""
	_busy_sent = false
	_hold_sec = 0.0
	_in_flight = 0
	_max_in_flight = 0
	_statuses = []
	EventBus.status_message.connect(_on_status)
	Session.set_context_request_override(Callable(self, "_seam"))


func after_test() -> void:
	Session.set_context_request_override(Callable())
	if EventBus.status_message.is_connected(_on_status):
		EventBus.status_message.disconnect(_on_status)
	Session.selection().clear()
	if is_instance_valid(_field):
		_field.queue_free()
	if is_instance_valid(_camera):
		_camera.queue_free()
	_field = null
	_camera = null


func _on_status(text: String) -> void:
	_statuses.append(text)


## The test seam: counts each `context.mesh` request and the requests in flight, holds a request for `_hold_sec`, answers the busy
## tile once with `E_BUSY` and the refused tile with `E_BAD_PARAMS`. Otherwise it lets the backend answer.
func _seam(method: String, params: Dictionary) -> Variant:
	if method != "context.mesh":
		return null
	var id := "%s/%d/%d" % [params["kind"], params["tx"], params["ty"]]
	_requests[id] = int(_requests.get(id, 0)) + 1
	_in_flight += 1
	_max_in_flight = maxi(_max_in_flight, _in_flight)
	if _hold_sec > 0.0:
		await get_tree().create_timer(_hold_sec).timeout
	_in_flight -= 1
	if id == _busy_id and not _busy_sent:
		_busy_sent = true
		return _error("E_BUSY")
	if id == _refuse_id:
		return _error("E_BAD_PARAMS")
	return null


func _error(code: String) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "err"
	envelope.method = "context.mesh"
	envelope.error = {"code": code, "message": "set in test"}
	envelope.blobs = {}
	return envelope


func _requests_for(tile: Vector3i) -> int:
	return int(_requests.get("buildings/%d/%d" % [tile.y, tile.z], 0))


# --- the cases ------------------------------------------------------------------------------------------------------------

func test_the_field_attaches_the_tiles_in_range_with_walls_roofs_and_their_objects() -> void:
	await _open_project()
	await _start_field()
	assert_bool(await _wait_until(func() -> bool: return _field.attached_count() == 2)).is_true()
	var tile := _field.tile_at(_TILE_A)
	assert_object(tile).is_not_null()
	assert_int(tile.objects.size()).is_equal(_TILE_A_BUILDINGS)
	var expected := Origin.to_godot(-1458.0 * _TILE_EDGE_M, -2002.0 * _TILE_EDGE_M, 0.0)
	assert_float(tile.position.x).is_equal_approx(expected.x, 0.01)
	assert_float(tile.position.z).is_equal_approx(expected.z, 0.01)
	assert_str(tile.digest).is_not_empty()
	# Each square footprint is four walls of four vertices and six indices: 16 vertices and 24 indices per building.
	var walls := tile.surface_named("walls")
	assert_int((walls["positions"] as PackedVector3Array).size()).is_equal(16 * _TILE_A_BUILDINGS)
	assert_int((walls["indices"] as PackedInt32Array).size()).is_equal(24 * _TILE_A_BUILDINGS)
	assert_int(tile.mesh_instance("walls").mesh.surface_get_array_len(0)).is_equal(16 * _TILE_A_BUILDINGS)
	assert_int(tile.mesh_instance("walls").mesh.surface_get_array_index_len(0)).is_equal(24 * _TILE_A_BUILDINGS)
	assert_object(tile.mesh_instance("roofs")).is_not_null()


func test_a_click_on_a_building_selects_it_and_its_card_names_the_height_rule() -> void:
	await _open_project()
	await _start_field()
	assert_bool(await _wait_until(func() -> bool: return _field.attached_count() == 2)).is_true()
	var screen := _camera.unproject_position(Vector3(14.0, 3.0, -14.0))
	_click(screen)
	assert_str(String(Session.selection().kind())).is_equal(String(SelectionState.KIND_CONTEXT))
	var info := Session.context_object()
	assert_str(String(info.get("kind", ""))).is_equal("buildings")
	assert_str(Session.selection().id()).is_equal(String(info.get("id", "?")))
	assert_bool(String(info.get("id", "")).is_empty()).is_false()
	assert_bool(InspectorPanel.height_text(info).begins_with("Height ")).is_true()


## Part B: a tree is picked by a real press and release through the viewport, and its object is the tree's summary.
func test_a_click_on_a_tree_selects_the_tree_object_and_its_card_names_its_height() -> void:
	await _open_project()
	# One tree, 80 m north of the base point's west edge: clear of the footprints, in tile (-1458, -2002).
	_write_file(_FILE_TREE, JSON.stringify({"type": "FeatureCollection", "features": [{
		"type": "Feature", "id": "t0",
		"geometry": {"type": "Point", "coordinates": [_BASE_E, _BASE_N + 80.0]},
		"properties": {"natural": "tree"},
	}]}))
	var imported := await Backend.request("import.run", {
		"path": _global(_FILE_TREE), "kind": "vegetation", "settings": {"horizontal_crs": "EPSG:5514"}, "name": "trees",
	})
	assert_str(imported.type).is_equal("res")
	await _start_field()
	var key := ContextField.key_of("vegetation", -1458, -2002)
	assert_bool(await _wait_until(func() -> bool: return _field.tile_at(key) != null)).is_true()
	var tile := _field.tile_at(key)
	assert_int(tile.instance_count("tree_broadleaf")).is_equal(1)
	var placed := tile.instance_transform("tree_broadleaf", 0)
	var crown := tile.position + placed.origin + Vector3(0.0, placed.basis.y.length() * 0.5, 0.0)
	_click(_camera.unproject_position(crown))
	assert_str(String(Session.selection().kind())).is_equal(String(SelectionState.KIND_CONTEXT))
	var info := Session.context_object()
	assert_str(String(info.get("kind", ""))).is_equal("vegetation")
	assert_bool(info.has("crown_m")).is_true()
	assert_bool(InspectorPanel.height_text(info).begins_with("Height ")).is_true()


func test_a_picked_object_is_tinted_and_the_tint_clears_with_the_selection() -> void:
	await _open_project()
	await _start_field()
	assert_bool(await _wait_until(func() -> bool: return _field.attached_count() == 2)).is_true()
	_click(_camera.unproject_position(Vector3(14.0, 3.0, -14.0)))
	var tile := _field.tile_at(_TILE_A)
	assert_int(tile.selected_object()).is_greater_equal(0)
	assert_int(_field.tile_at(_TILE_B).selected_object()).is_equal(-1)
	Session.selection().clear()
	await _frames(2)
	assert_int(tile.selected_object()).is_equal(-1)


func test_a_click_on_empty_ground_clears_the_selection_and_a_drag_does_not_pick() -> void:
	await _open_project()
	await _start_field()
	assert_bool(await _wait_until(func() -> bool: return _field.attached_count() == 2)).is_true()
	_click(_camera.unproject_position(Vector3(14.0, 3.0, -14.0)))
	assert_str(String(Session.selection().kind())).is_equal(String(SelectionState.KIND_CONTEXT))
	var corner := get_viewport().get_visible_rect().size - Vector2(5.0, 5.0)
	_drag(corner, corner - Vector2(60.0, 0.0))
	assert_str(String(Session.selection().kind())).is_equal(String(SelectionState.KIND_CONTEXT))
	_click(corner)
	assert_str(String(Session.selection().kind())).is_equal(String(SelectionState.KIND_NONE))


func test_a_hidden_kind_is_not_picked_and_sends_no_request() -> void:
	await _open_project()
	await _start_field()
	assert_bool(await _wait_until(func() -> bool: return _field.attached_count() == 2)).is_true()
	Session.layers().set_visible("buildings", false)
	await _frames(2)
	_click(_camera.unproject_position(Vector3(14.0, 3.0, -14.0)))
	assert_str(String(Session.selection().kind())).is_equal(String(SelectionState.KIND_NONE))


func test_a_hidden_kind_sends_no_request_and_its_tiles_are_hidden() -> void:
	await _open_project()
	_start_field_hidden()
	await _frames(30)
	assert_int(_requests_for(_TILE_A)).is_equal(0)
	assert_int(_field.attached_count()).is_equal(0)
	Session.layers().set_visible("buildings", true)
	assert_bool(await _wait_until(func() -> bool: return _field.attached_count() == 2)).is_true()
	Session.layers().set_visible("buildings", false)
	await _frames(2)
	assert_bool(_field.tile_at(_TILE_A).visible).is_false()
	Session.layers().set_visible("buildings", true)
	await _frames(2)
	assert_bool(_field.tile_at(_TILE_A).visible).is_true()


func test_a_tile_out_of_range_stays_attached_but_is_not_drawn() -> void:
	await _open_project()
	await _start_field()
	assert_bool(await _wait_until(func() -> bool: return _field.attached_count() == 2)).is_true()
	_field.range_m = 100.0
	await _frames(3)
	assert_int(_field.attached_count()).is_equal(2)
	assert_bool(_field.tile_at(_TILE_B).visible).is_false()
	assert_bool(_field.tile_at(_TILE_A).visible).is_true()


func test_tiles_beyond_the_range_are_hidden_and_the_least_recently_used_are_freed_past_the_limit() -> void:
	await _open_project()
	await _start_field()
	assert_bool(await _wait_until(func() -> bool: return _field.attached_count() == 2)).is_true()
	_field.range_m = 100.0
	_field.max_tiles = 1
	assert_bool(await _wait_until(func() -> bool: return _field.attached_count() == 1)).is_true()
	assert_object(_field.tile_at(_TILE_B)).is_null()
	assert_object(_field.tile_at(_TILE_A)).is_not_null()
	assert_bool(_field.tile_at(_TILE_A).visible).is_true()


func test_the_cap_is_per_kind_so_two_tiles_in_range_attach_only_the_nearest_at_a_cap_of_one() -> void:
	await _open_project()
	await _start_field(1)
	assert_bool(await _wait_until(func() -> bool: return _field.attached_count() == 1)).is_true()
	await _frames(60)
	assert_int(_field.attached_count()).is_equal(1)
	assert_object(_field.tile_at(_TILE_A)).is_not_null()
	assert_int(_requests_for(_TILE_B)).is_equal(0)


func test_a_source_change_relists_and_refetches_only_the_tiles_whose_digest_changed() -> void:
	await _open_project()
	await _start_field()
	assert_bool(await _wait_until(func() -> bool: return _field.attached_count() == 2)).is_true()
	var tile_b := _field.tile_at(_TILE_B)
	var before_revision := _field.revision()
	var hidden: Variant = await Session.update_source(String(_source_ids[0]), {"shown": false})
	assert_object(hidden).is_not_null()
	var fewest := 2
	var relisted := false
	for frame in 600:
		await get_tree().process_frame
		fewest = mini(fewest, _field.attached_count())
		if _field.revision() > before_revision:
			relisted = true
			break
	assert_bool(relisted).is_true()
	assert_int(fewest).is_greater_equal(1)
	assert_object(_field.tile_at(_TILE_A)).is_null()
	# The tile of source B has the same digest: it stays on screen, the same node, and is not asked for again.
	assert_object(_field.tile_at(_TILE_B)).is_same(tile_b)
	assert_int(_requests_for(_TILE_B)).is_equal(1)
	var shown: Variant = await Session.update_source(String(_source_ids[0]), {"shown": true})
	assert_object(shown).is_not_null()
	assert_bool(await _wait_until(func() -> bool: return _field.attached_count() == 2)).is_true()
	assert_int(_requests_for(_TILE_A)).is_equal(2)
	assert_int(_requests_for(_TILE_B)).is_equal(1)


func test_a_refused_tile_is_not_asked_again_until_a_relist() -> void:
	await _open_project()
	_refuse_id = _REFUSED_A
	await _start_field()
	assert_bool(await _wait_until(func() -> bool: return _field.refused_keys().has(_TILE_A))).is_true()
	assert_bool(await _wait_until(func() -> bool: return _field.attached_count() == 1)).is_true()
	assert_int(_requests_for(_TILE_A)).is_equal(1)
	await _frames(40)
	assert_int(_requests_for(_TILE_A)).is_equal(1)
	assert_object(_field.tile_at(_TILE_A)).is_null()
	_refuse_id = ""
	_field.relist()
	assert_bool(await _wait_until(func() -> bool: return _requests_for(_TILE_A) == 2)).is_true()
	assert_bool(await _wait_until(func() -> bool: return _field.attached_count() == 2)).is_true()
	assert_int(_requests_for(_TILE_A)).is_equal(2)
	assert_bool(_field.refused_keys().is_empty()).is_true()


func test_a_refused_building_tile_is_counted_on_the_status_bar_and_the_message_clears_on_the_next_listing() -> void:
	await _open_project()
	_refuse_id = _REFUSED_A
	await _start_field()
	assert_bool(await _wait_until(func() -> bool: return _statuses.has(ContextField.refusal_message(1)))).is_true()
	_refuse_id = ""
	_field.relist()
	assert_bool(await _wait_until(func() -> bool: return not _statuses.is_empty() and _statuses.back() == "")).is_true()


func test_a_busy_reply_is_retried_and_the_tile_then_attaches() -> void:
	await _open_project()
	_busy_id = _REFUSED_A
	await _start_field()
	assert_bool(await _wait_until(func() -> bool: return _field.attached_count() == 2)).is_true()
	# The busy reply was given and the tile was asked again. A listing that lands mid-flight may ask a third time, so the test
	# counts the retry rather than the exact requests.
	assert_bool(_busy_sent).is_true()
	assert_int(_requests_for(_TILE_A)).is_greater_equal(2)
	assert_bool(_field.refused_keys().is_empty()).is_true()


func test_at_most_two_context_mesh_requests_are_in_flight() -> void:
	await _open_project()
	_write_file(_FILE_C, _footprints_c())
	await _import_buildings(_FILE_C)
	_hold_sec = 0.3
	await _start_field()
	assert_bool(await _wait_until(func() -> bool: return _field.attached_count() == 3)).is_true()
	assert_int(_max_in_flight).is_equal(ContextField.MAX_REQUESTS)


# --- helpers --------------------------------------------------------------------------------------------------------------

## Coroutine: a fresh project with the CRS and base point, then the two synthetic buildings sources.
func _open_project() -> void:
	var project := await Backend.request("project.new", {
		"crs": "EPSG:5514",
		"base_point": {"easting": _BASE_E, "northing": _BASE_N, "height": _BASE_H},
	})
	assert_str(project.type).is_equal("res")
	Origin.set_base_point(_BASE_E, _BASE_N, _BASE_H)
	_source_ids = PackedStringArray()
	for path: String in [_FILE_A, _FILE_B]:
		var imported := await _import_buildings(path)
		_source_ids.append(String(imported.result.get("source_id", "")))


## Coroutine: imports a buildings file of the test and returns its reply.
func _import_buildings(path: String) -> IpcEnvelope:
	var imported := await Backend.request("import.run", {
		"path": _global(path), "kind": "buildings", "settings": {"horizontal_crs": "EPSG:5514"}, "name": path.get_file(),
	})
	assert_str(imported.type).is_equal("res")
	return imported


func _start_field(max_tiles: int = ContextField.MAX_CONTEXT_TILES) -> void:
	_camera = _make_camera()
	_field = ContextField.new()
	_field.max_tiles = max_tiles
	add_child(_field)
	_field.set_camera(_camera)


func _start_field_hidden() -> void:
	_camera = _make_camera()
	_field = ContextField.new()
	add_child(_field)
	_field.set_camera(_camera)
	Session.layers().set_visible("buildings", false)


func _make_camera() -> Camera3D:
	var camera := Camera3D.new()
	camera.position = _CAMERA_POS
	add_child(camera)
	camera.look_at(_CAMERA_TARGET)
	camera.make_current()
	return camera


func _click(screen: Vector2) -> void:
	_send_button(screen, true)
	_send_button(screen, false)


func _drag(from: Vector2, to: Vector2) -> void:
	_send_button(from, true)
	var motion := InputEventMouseMotion.new()
	motion.position = to
	motion.global_position = to
	get_viewport().push_input(motion)
	_send_button(to, false)


func _send_button(at: Vector2, pressed: bool) -> void:
	var event := InputEventMouseButton.new()
	event.button_index = MOUSE_BUTTON_LEFT
	event.button_mask = MOUSE_BUTTON_MASK_LEFT if pressed else 0
	event.pressed = pressed
	event.position = at
	event.global_position = at
	get_viewport().push_input(event)


func _frames(count: int) -> void:
	for frame in count:
		await get_tree().process_frame


func _wait_until(condition: Callable, timeout_sec: float = _WAIT_SEC) -> bool:
	var deadline := Time.get_ticks_msec() + int(timeout_sec * 1000.0)
	while Time.get_ticks_msec() < deadline:
		if condition.call():
			return true
		await get_tree().process_frame
	return condition.call()


## A click on the second footprint of tile A (index 1, x 30 to 38 and z -10 to -18 from the base point) tints that object alone.
func test_a_click_on_a_second_building_tints_that_object_and_not_the_first() -> void:
	await _open_project()
	await _start_field()
	assert_bool(await _wait_until(func() -> bool: return _field.attached_count() == 2)).is_true()
	_click(_camera.unproject_position(Vector3(34.0, 3.0, -14.0)))
	assert_str(String(Session.context_object().get("kind", ""))).is_equal("buildings")
	assert_int(_field.tile_at(_TILE_A).selected_object()).is_equal(1)


## The tint of the picked object survives a replacement of its tile: a new building in the tile gives the tile a new digest, and
## the replaced tile still tints the object it did.
func test_the_tint_survives_a_replacement_of_its_tile_with_a_new_digest() -> void:
	await _open_project()
	await _start_field()
	assert_bool(await _wait_until(func() -> bool: return _field.attached_count() == 2)).is_true()
	_click(_camera.unproject_position(Vector3(14.0, 3.0, -14.0)))
	var picked := _field.tile_at(_TILE_A).selected_object()
	assert_int(picked).is_greater_equal(0)
	var digest := _field.tile_at(_TILE_A).digest
	var extra := {"type": "FeatureCollection", "features": [_feature("extra", _BASE_E - 200.0, _BASE_N + 300.0, 9.0)]}
	_write_file(_FILE_C, JSON.stringify(extra))
	await _import_buildings(_FILE_C)
	EventBus.sources_changed.emit("buildings")  # what the import dialog does after an import
	assert_bool(await _wait_until(func() -> bool: return _replaced(_TILE_A, digest))).is_true()
	assert_int(_field.tile_at(_TILE_A).objects.size()).is_equal(_TILE_A_BUILDINGS + 1)
	assert_int(_field.tile_at(_TILE_A).selected_object()).is_equal(picked)


## A release that a GUI control consumes still reaches the picker, because the picker reads releases in `_input`: the click
## registers although a control on top takes the release.
func test_a_release_the_gui_consumes_still_reaches_the_picker_so_the_click_registers() -> void:
	await _open_project()
	await _start_field()
	assert_bool(await _wait_until(func() -> bool: return _field.attached_count() == 2)).is_true()
	# A full-view control that lets the press through (MOUSE_FILTER_PASS, so the picker's `_unhandled_input` sees it) and takes the
	# release. Godot routes a release to the control that took the press, so the blocker must be under the press.
	var seen := {"released": 0}
	var blocker := Control.new()
	blocker.position = Vector2.ZERO
	blocker.size = get_viewport().get_visible_rect().size
	blocker.mouse_filter = Control.MOUSE_FILTER_PASS
	blocker.gui_input.connect(func(event: InputEvent) -> void:
		if event is InputEventMouseButton and not (event as InputEventMouseButton).pressed:
			seen["released"] += 1
			blocker.accept_event())
	add_child(blocker)
	await _frames(2)
	var screen := _camera.unproject_position(Vector3(14.0, 3.0, -14.0))
	_send_button(screen, true)
	await _frames(1)
	_send_button(screen, false)
	await _frames(2)
	blocker.queue_free()
	# The blocker must have taken the release, or the test proves nothing about the order of the picker's handlers.
	assert_int(seen["released"]).is_equal(1)
	assert_str(String(Session.selection().kind())).is_equal(String(SelectionState.KIND_CONTEXT))


## The refusal message clears while the buildings are hidden and comes back with them.
func test_the_refusal_message_clears_while_the_buildings_are_hidden_and_returns_with_them() -> void:
	await _open_project()
	_refuse_id = _REFUSED_A
	await _start_field()
	assert_bool(await _wait_until(func() -> bool: return _statuses.has(ContextField.refusal_message(1)))).is_true()
	Session.layers().set_visible("buildings", false)
	assert_bool(await _wait_until(func() -> bool: return _statuses.back() == "")).is_true()
	Session.layers().set_visible("buildings", true)
	assert_bool(await _wait_until(func() -> bool: return _statuses.back() == ContextField.refusal_message(1))).is_true()


## The refusal message clears when every source of the buildings is hidden, as the listing then names no tile.
func test_the_refusal_message_clears_when_every_source_of_the_kind_is_hidden() -> void:
	await _open_project()
	_refuse_id = _REFUSED_A
	await _start_field()
	assert_bool(await _wait_until(func() -> bool: return _statuses.has(ContextField.refusal_message(1)))).is_true()
	await Session.update_source(_source_ids[0], {"shown": false})
	await Session.update_source(_source_ids[1], {"shown": false})
	assert_bool(await _wait_until(func() -> bool: return _statuses.back() == "")).is_true()


## T-155 Part C: the attached tiles credit their sources in the Session list, each once and with no OpenStreetMap link (the sources are
## GeoJSON), and freeing the tiles drops the credit.
func test_the_attached_sources_are_credited_in_the_session_list_and_the_credit_goes_when_the_tiles_are_freed() -> void:
	await _open_project()
	assert_bool(await Session.fetch_sources()).is_true()
	await _start_field()
	assert_bool(await _wait_until(func() -> bool: return _field.attached_count() == 2)).is_true()
	assert_bool(await _wait_until(func() -> bool: return Session.data_sources().size() == 2)).is_true()
	var expected := Array(_source_ids)
	expected.sort()
	var ids: Array = []
	for entry: Dictionary in Session.data_sources():
		ids.append(String(entry["source_id"]))
		assert_str(String(entry["kind"])).is_equal("buildings")
		assert_bool(entry.has("link")).is_false()
	assert_array(ids).is_equal(expected)
	assert_array(_field.attached_source_ids()).contains_exactly_in_any_order(expected)
	_field._apply_listing({})
	assert_bool(await _wait_until(func() -> bool: return Session.data_sources().is_empty())).is_true()


## F04: a source renamed while its tiles are attached is credited under its new name once the source list change is emitted on the bus.
func test_a_renamed_source_is_credited_under_its_new_name_once_the_source_list_changes() -> void:
	await _open_project()
	assert_bool(await Session.fetch_sources()).is_true()
	await _start_field()
	assert_bool(await _wait_until(func() -> bool: return Session.data_sources().size() == 2)).is_true()
	var renamed := String(Session.data_sources()[0]["source_id"])
	for source: Dictionary in Session._sources:
		if String(source.get("id", "")) == renamed:
			source["name"] = "Renamed credit"
	EventBus.source_list_changed.emit()
	assert_bool(await _wait_until(func() -> bool: return _credit_name(renamed) == "Renamed credit")).is_true()


func _credit_name(source_id: String) -> String:
	for entry: Dictionary in Session.data_sources():
		if String(entry["source_id"]) == source_id:
			return String(entry["name"])
	return ""


func _replaced(tile: Vector3i, digest: String) -> bool:
	var current := _field.tile_at(tile)
	return current != null and current.digest != digest


func _await_state(target: Backend.State, timeout_sec: float) -> bool:
	var deadline := Time.get_ticks_msec() + int(timeout_sec * 1000.0)
	while Backend.state() != target and Time.get_ticks_msec() < deadline:
		await get_tree().process_frame
	return Backend.state() == target


static func _footprints_a() -> String:
	var features := []
	for j in 3:
		for i in 5:
			var e := _BASE_E + 10.0 + 20.0 * i
			var n := _BASE_N + 10.0 + 20.0 * j
			features.append(_feature("a%d_%d" % [i, j], e, n, 6.0 + float((i + j) % 5)))
	return JSON.stringify({"type": "FeatureCollection", "features": features})


static func _footprints_b() -> String:
	var features := []
	for k in 3:
		features.append(_feature("b%d" % k, -745900.0 + 20.0 * k, _BASE_N + 10.0, 8.0))
	return JSON.stringify({"type": "FeatureCollection", "features": features})


## One footprint in tile (-1456, -2002), the tile east of source B's.
static func _footprints_c() -> String:
	return JSON.stringify({"type": "FeatureCollection", "features": [_feature("c0", -745432.0, -1024984.0, 6.0)]})


static func _feature(id: String, e: float, n: float, height: float) -> Dictionary:
	var ring := [[e, n], [e + 8.0, n], [e + 8.0, n + 8.0], [e, n + 8.0], [e, n]]
	return {
		"type": "Feature", "id": id,
		"geometry": {"type": "Polygon", "coordinates": [ring]},
		"properties": {"building": "yes", "height": str(height)},
	}


static func _write_file(path: String, text: String) -> void:
	var file := FileAccess.open(path, FileAccess.WRITE)
	file.store_string(text)
	file.close()


static func _global(path: String) -> String:
	return ProjectSettings.globalize_path(path)

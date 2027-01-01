extends GdUnitTestSuite
## The Layers panel (T-142): its rows, their texts, tooltips and colours, the eyes (a group's layer and a source's shown flag, with
## the wait for the terrain's new revision), the selection, the context menu and the removal, the Delete and Ctrl+Shift+D keys, the
## focus of the controls, and the empty state. The panel runs against a scripted source seam ([Session.set_source_request_override]);
## the shell tests push their keys through the viewport, as the timeline tests do.

const _SHELL_SCENE := "res://addons/coypu_shell/ui/shell/ui_shell.tscn"
const _THEME := "res://addons/coypu_shell/ui/theme/engineering_theme.tres"
const _SANDBOX_THEME := "res://addons/coypu_shell/ui/theme/sandbox_theme.tres"
const _RUN_ID := "layers_panel_test_run"
const _ALIGNMENT_1 := {"alignment_id": "al-1", "name": "Kralupy line", "mode": "heavy_rail", "station_start": 0.0,
	"station_end": 18184.97, "length": 18184.97, "warnings": [], "profile_idealised": false}
const _ALIGNMENT_2 := {"alignment_id": "al-2", "name": "", "mode": "tram", "station_start": 0.0,
	"station_end": 500.0, "length": 500.0, "warnings": [], "profile_idealised": false}
const _SECOND_ALIGNMENT_TIP := "Unnamed alignment\nkm 0.000 – km 0.500 · 500.00 m"
## T-265: a trolleybus and a road alignment, listed under the Road group.
const _BUS := {"alignment_id": "al-bus", "name": "Trolleybus link", "mode": "trolleybus", "station_start": 0.0,
	"station_end": 600.0, "length": 600.0, "warnings": [], "profile_idealised": false}
const _SERVICE := {"alignment_id": "al-service", "name": "Service road", "mode": "road_service", "station_start": 0.0,
	"station_end": 400.0, "length": 400.0, "warnings": [], "profile_idealised": false}
const _UNAVAILABLE_TIP := "Its files are not in this project file. Import it again to use it."

## The seam's answers by method, as in the selection tests; the methods asked, in order; the last params; and what the test records.
var _replies: Dictionary = {}
var _requests := PackedStringArray()
## The params of each method's last request: a `source.list` made by the sources signal does not hide a `source.update`'s.
var _params: Dictionary = {}
var _statuses := PackedStringArray()
var _removed := PackedStringArray()
var _gate := [false]
## The window size before a shell test changed it; the runner's window is 64 by 64 pixels, so the shell sets its own and restores it.
var _window_size := Vector2i.ZERO
## The shell the last shell test made: its dialogs are closed before the test's host is freed, so no popup outlives its window.
var _shell: UiShell = null


func before_test() -> void:
	_replies = {}
	_requests = PackedStringArray()
	_params = {}
	_statuses = PackedStringArray()
	_removed = PackedStringArray()
	_gate = [false]
	_window_size = get_window().size
	Session.set_source_request_override(_seam)
	Session.layers().define("track", "Track")
	Session.layers().define("terrain", "Terrain")
	Session.layers().set_opacity("terrain", 1.0)
	Session.layers().define("imagery", "Imagery")
	EventBus.status_message.connect(_record_status)


func after_test() -> void:
	EventBus.status_message.disconnect(_record_status)
	# A reply still held by a test is released, so its coroutine ends with the test.
	_gate[0] = true
	if is_instance_valid(_shell):
		_shell.close_dialogs()
	_shell = null
	get_window().size = _window_size
	Session.set_data_sources([] as Array[Dictionary])
	Session.selection().clear()
	Session.layers().define("imagery", "Imagery")
	Session.layers().undefine(LayersPanel.ROAD_GROUP)
	# The mirror is emptied through the seam, which is cleared only after the listing is answered.
	_replies = {"source.list": _res({"sources": []})}
	Session.fetch_sources()
	Session.set_source_request_override(Callable())
	Session.set_import_coypu_result({})


func _record_status(text: String) -> void:
	_statuses.append(text)


func _record_removal(source_id: String) -> void:
	_removed.append(source_id)


func _seam(method: String, params: Dictionary) -> Variant:
	_requests.append(method)
	_params[method] = params
	var reply: Variant = _replies.get(method)
	if reply is Callable:
		return await (reply as Callable).call(params)
	return reply


## Holds a reply until the test sets `_gate[0]`, then answers `reply` (a `source.update` that is still in flight).
func _held(_params: Dictionary) -> IpcEnvelope:
	while not _gate[0]:
		await get_tree().process_frame
	return _held_reply


var _held_reply: IpcEnvelope


func _res(result: Dictionary) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.result = result
	envelope.blobs = {}
	return envelope


func _err(code: String, message: String) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "err"
	envelope.error = {"code": code, "message": message}
	envelope.blobs = {}
	return envelope


func _source(source_id: String, kind: String, source_name: String, extra: Dictionary = {}) -> Dictionary:
	var source := {
		"id": source_id, "kind": kind, "name": source_name, "format_id": "test", "object_count": 0,
		"imported_at": "", "attribution": "", "licence": "", "surface_model": false, "available": true,
		"shown": true, "resolution_m": null, "read_only": [],
	}
	source.merge(extra, true)
	return source


## The fixture: two terrain sources (a surface model, and one whose files are not in the project), two imagery sources (one hidden) and
## one of an unknown kind, in reply order; and two alignments, the second unnamed.
func _fixture_sources() -> Array:
	return [
		_source("t-coarse", "terrain", "Synthetic coarse surface", {"surface_model": true, "resolution_m": 30.0}),
		_source("t-cutting", "terrain", "Synthetic cutting", {"available": false, "resolution_m": 1.0}),
		_source("i-ortho", "imagery", "Synthetic orthophoto"),
		_source("i-hidden", "imagery", "Synthetic aerial", {"shown": false}),
		_source("o-other", "other", "Other kind"),
	]


func _seed_fixture() -> void:
	_replies["source.list"] = _res({"sources": _fixture_sources()})
	Session.fetch_sources()
	Session.set_import_coypu_result({"alignments": [_ALIGNMENT_1, _ALIGNMENT_2], "runs": []})


func _settle() -> void:
	await get_tree().process_frame
	await get_tree().process_frame


## A panel in a host that takes the engineering theme, sized `size`.
func _make_panel(size: Vector2 = Vector2(300.0, 480.0)) -> LayersPanel:
	# The runner's window is 64 by 64 pixels: the panel must lie inside it for the real clicks of the tests (after_test restores it).
	get_window().size = Vector2i(size)
	var host := Control.new()
	host.theme = load(_THEME) as Theme
	host.set_anchors_preset(Control.PRESET_TOP_LEFT)
	host.size = size
	add_child(host)
	auto_free(host)
	var panel := LayersPanel.new()
	panel.fold_below_px = 0.0
	host.add_child(panel)
	panel.position = Vector2.ZERO
	panel.size = size
	await _settle()
	return panel


func _top_items(panel: LayersPanel) -> Array[TreeItem]:
	var items: Array[TreeItem] = []
	for item: TreeItem in panel.tree().get_root().get_children():
		items.append(item)
	return items


func _theme_colour(token: String) -> Color:
	return (load(_THEME) as Theme).get_color(token, "LayersPanel")


func _eye_tip(item: TreeItem) -> String:
	return item.get_button_tooltip_text(0, 0)


## Every opaque pixel of `texture` has the RGB of `colour` (a byte's rounding allowed), and there is at least one.
func _assert_pixels_in(texture: Texture2D, colour: Color, where: String) -> void:
	var image := texture.get_image()
	var opaque := 0
	for y in image.get_height():
		for x in image.get_width():
			var pixel := image.get_pixel(x, y)
			if pixel.a < 0.5:
				continue
			opaque += 1
			var same := absf(pixel.r - colour.r) < 0.01 and absf(pixel.g - colour.g) < 0.01 and absf(pixel.b - colour.b) < 0.01
			assert_bool(same).append_failure_message("%s: pixel %s is not the dimmed colour %s" % [where, pixel, colour]).is_true()
			if not same:
				return
	assert_int(opaque).append_failure_message("%s: the icon has no opaque pixel" % where).is_greater(0)


## Every pixel of `texture` has the alpha of `source` within a byte's rounding, so the tint kept the icon's shape: a transparent
## pixel that became opaque shows up here even when its colour is right.
func _assert_alpha_of(texture: Texture2D, source: Texture2D, where: String) -> void:
	var tinted := texture.get_image()
	var plain := source.get_image()
	assert_bool(tinted.get_size() == plain.get_size()).append_failure_message("%s: the tinted icon is not the source's size" % where).is_true()
	if tinted.get_size() != plain.get_size():
		return
	for y in plain.get_height():
		for x in plain.get_width():
			var difference := absf(tinted.get_pixel(x, y).a - plain.get_pixel(x, y).a)
			var same := difference <= 1.0 / 255.0 + 0.001
			assert_bool(same).append_failure_message("%s: pixel %d,%d has alpha %s, the source %s" % [where, x, y, tinted.get_pixel(x, y).a, plain.get_pixel(x, y).a]).is_true()
			if not same:
				return


# --- the rows --------------------------------------------------------------------------------------------------------

func test_groups_and_their_children_follow_the_inputs_in_order() -> void:
	_seed_fixture()
	var panel := await _make_panel()
	var groups := _top_items(panel)
	assert_int(groups.size()).is_equal(3)
	assert_str(groups[0].get_text(0)).is_equal("Tracks")
	assert_str(groups[1].get_text(0)).is_equal("Terrain")
	assert_str(groups[2].get_text(0)).is_equal("Imagery")
	var track := groups[0].get_children()
	assert_int(track.size()).is_equal(2)
	var terrain := groups[1].get_children()
	assert_int(terrain.size()).is_equal(2)
	assert_str(terrain[0].get_text(0)).is_equal("Synthetic coarse surface · surface model")
	assert_str(terrain[1].get_text(0)).is_equal("Synthetic cutting")
	assert_str(terrain[1].get_text(1)).is_equal("unavailable")
	var imagery := groups[2].get_children()
	assert_int(imagery.size()).is_equal(2)
	assert_str(imagery[0].get_text(0)).is_equal("Synthetic orthophoto")
	assert_str(imagery[1].get_text(0)).is_equal("Synthetic aerial")


## T-265: the trolleybus and road alignments are under the Road group, the rail ones under Track, each group in the order the session
## lists them; the Road group's eye hides its layer.
func test_the_streets_are_under_the_road_group_and_the_rail_alignments_under_track() -> void:
	Session.layers().define(LayersPanel.ROAD_GROUP, "Road")
	Session.set_import_coypu_result({"alignments": [_BUS, _ALIGNMENT_1, _SERVICE, _ALIGNMENT_2], "runs": []})
	var panel := await _make_panel()
	var track := panel.row(LayersPanel.ROW_LAYER, "track")
	var road := panel.row(LayersPanel.ROW_LAYER, LayersPanel.ROAD_GROUP)
	assert_object(road).is_not_null()
	assert_str(road.get_text(0)).is_equal("Road")
	assert_int(road.get_index()).is_equal(track.get_index() + 1)
	var rail_ids: Array[String] = []
	for item: TreeItem in track.get_children():
		rail_ids.append(String(item.get_metadata(0).get("id", "")))
	var road_ids: Array[String] = []
	for item: TreeItem in road.get_children():
		road_ids.append(String(item.get_metadata(0).get("id", "")))
	assert_array(rail_ids).is_equal(["al-1", "al-2"])
	assert_array(road_ids).is_equal(["al-bus", "al-service"])
	assert_str(panel.row(LayersPanel.ROW_ALIGNMENT, "al-bus").get_tooltip_text(0)).is_equal("Trolleybus link\nkm 0.000 – km 0.600 · 600.00 m")
	panel.press_eye(road)
	assert_bool(Session.layers().is_visible(LayersPanel.ROAD_GROUP)).is_false()
	await _settle()
	assert_that(panel.row(LayersPanel.ROW_ALIGNMENT, "al-bus").get_custom_color(0)).is_equal(_theme_colour("dimmed"))
	assert_bool(Session.layers().is_visible("track")).is_true()


## T-265: a project with no trolleybus or road alignment lists no Road group, though its layer is defined.
func test_a_rail_project_has_no_road_group() -> void:
	Session.layers().define(LayersPanel.ROAD_GROUP, "Road")
	Session.set_import_coypu_result({"alignments": [_ALIGNMENT_1, _ALIGNMENT_2], "runs": []})
	var panel := await _make_panel()
	assert_object(panel.row(LayersPanel.ROW_LAYER, "track")).is_not_null()
	assert_object(panel.row(LayersPanel.ROW_LAYER, LayersPanel.ROAD_GROUP)).is_null()


func test_the_unknown_kind_has_no_row() -> void:
	_seed_fixture()
	var panel := await _make_panel()
	assert_object(panel.row(LayersPanel.ROW_SOURCE, "o-other")).is_null()


func test_a_group_whose_layer_is_not_defined_has_no_row() -> void:
	# LayerState has no undefine: the imagery entry is taken out here, and after_test defines it again.
	(Session.layers().get("_layers") as Dictionary).erase("imagery")
	(Session.layers().get("_order") as Array).erase("imagery")
	_seed_fixture()
	var panel := await _make_panel()
	var groups := _top_items(panel)
	assert_int(groups.size()).is_equal(2)
	assert_str(groups[0].get_text(0)).is_equal("Tracks")
	assert_str(groups[1].get_text(0)).is_equal("Terrain")
	assert_object(panel.row(LayersPanel.ROW_SOURCE, "i-ortho")).is_null()
	assert_object(panel.row(LayersPanel.ROW_LAYER, "imagery")).is_null()


## T-178: a derived parallel track is listed by its own name, which the backend gives ("<reference> (left)" by default).
func test_a_derived_parallel_track_is_listed_by_its_own_name() -> void:
	var derived := _ALIGNMENT_1.duplicate(true)
	derived["alignment_id"] = "al-1-left"
	derived["name"] = "Kralupy line (left)"
	derived["design"] = true
	Session.set_import_coypu_result({"alignments": [_ALIGNMENT_1, derived], "runs": []})
	var panel := await _make_panel()
	assert_str(panel.row(LayersPanel.ROW_ALIGNMENT, "al-1").get_text(0)).is_equal(String(_ALIGNMENT_1["name"]))
	assert_str(panel.row(LayersPanel.ROW_ALIGNMENT, "al-1-left").get_text(0)).is_equal(String(derived["name"]) + ", design")


func test_texts_tooltips_and_suffix_are_right() -> void:
	_seed_fixture()
	var panel := await _make_panel()
	var first := panel.row(LayersPanel.ROW_ALIGNMENT, "al-1")
	assert_str(first.get_text(0)).is_equal("Kralupy line")
	assert_str(first.get_tooltip_text(0)).is_equal("Kralupy line\nkm 0.000 – km 18.185 · 18184.97 m")
	var second := panel.row(LayersPanel.ROW_ALIGNMENT, "al-2")
	assert_str(second.get_text(0)).is_equal("Unnamed alignment")
	assert_str(second.get_tooltip_text(0)).is_equal(_SECOND_ALIGNMENT_TIP)
	var coarse := panel.row(LayersPanel.ROW_SOURCE, "t-coarse")
	assert_str(coarse.get_text(0)).is_equal("Synthetic coarse surface · surface model")
	var cutting := panel.row(LayersPanel.ROW_SOURCE, "t-cutting")
	assert_str(cutting.get_tooltip_text(0)).is_equal("Synthetic cutting\nResolution 1.00 m\n" + _UNAVAILABLE_TIP)
	assert_str(_top_items(panel)[1].get_tooltip_text(0)).is_equal(LayersPanel.group_tooltips()["terrain"])
	assert_str(_top_items(panel)[2].get_tooltip_text(0)).is_equal(LayersPanel.group_tooltips()["imagery"])


## T-156 B2 (F60): an unavailable source is greyed in the dimmed token, not in the warning colour, and says so after its name.
func test_dimmed_colour_is_the_theme_token_and_marks_an_unavailable_source() -> void:
	_seed_fixture()
	var panel := await _make_panel()
	var dimmed := _theme_colour("dimmed")
	# T-265: every alignment is drawn, so no alignment row is dimmed while its group is shown.
	assert_that(panel.row(LayersPanel.ROW_ALIGNMENT, "al-2").get_custom_color(0)).is_not_equal(dimmed)
	assert_that(panel.row(LayersPanel.ROW_ALIGNMENT, "al-1").get_custom_color(0)).is_not_equal(dimmed)
	assert_that(panel.row(LayersPanel.ROW_SOURCE, "i-hidden").get_custom_color(0)).is_equal(dimmed)
	var cutting := panel.row(LayersPanel.ROW_SOURCE, "t-cutting")
	assert_that(cutting.get_custom_color(0)).is_equal(dimmed)
	assert_str(cutting.get_text(0)).is_equal("Synthetic cutting")
	assert_str(cutting.get_text(1)).is_equal("unavailable")
	assert_that(panel.row(LayersPanel.ROW_SOURCE, "t-coarse").get_custom_color(0)).is_not_equal(dimmed)


func test_a_group_eye_flips_the_layer_and_dims_its_children() -> void:
	_seed_fixture()
	var panel := await _make_panel()
	panel.press_eye(panel.row(LayersPanel.ROW_LAYER, "terrain"))
	assert_bool(Session.layers().is_visible("terrain")).is_false()
	# The change rebuilds the tree on the next frame, so the rows are read after it.
	await _settle()
	assert_str(_eye_tip(panel.row(LayersPanel.ROW_LAYER, "terrain"))).is_equal("Show")
	var coarse := panel.row(LayersPanel.ROW_SOURCE, "t-coarse")
	assert_that(coarse.get_custom_color(0)).is_equal(_theme_colour("dimmed"))
	# The child's own eye keeps its own state: the coarse source is shown, so its eye still says Hide.
	assert_str(_eye_tip(coarse)).is_equal("Hide")
	panel.press_eye(panel.row(LayersPanel.ROW_LAYER, "terrain"))
	await _settle()
	assert_bool(Session.layers().is_visible("terrain")).is_true()
	assert_that(panel.row(LayersPanel.ROW_SOURCE, "t-coarse").get_custom_color(0)).is_not_equal(_theme_colour("dimmed"))


func test_a_hidden_source_shows_the_show_tooltip_and_its_text_is_dimmed() -> void:
	_seed_fixture()
	var panel := await _make_panel()
	var hidden := panel.row(LayersPanel.ROW_SOURCE, "i-hidden")
	assert_str(_eye_tip(hidden)).is_equal("Show")
	assert_that(hidden.get_custom_color(0)).is_equal(_theme_colour("dimmed"))


# --- the eyes of sources ----------------------------------------------------------------------------------------

func test_a_source_eye_asks_for_the_flipped_flag_and_is_disabled_while_pending() -> void:
	_seed_fixture()
	var panel := await _make_panel()
	var updated := _fixture_sources()
	updated[0]["shown"] = false
	_held_reply = _res(updated[0])
	_replies["source.update"] = Callable(self, "_held")
	panel.press_eye(panel.row(LayersPanel.ROW_SOURCE, "t-coarse"))
	await _settle()
	assert_str(String(_params["source.update"]["source_id"])).is_equal("t-coarse")
	assert_bool(_params["source.update"]["shown"]).is_false()
	assert_bool(panel.is_pending("t-coarse")).is_true()
	var coarse_eye := panel.row(LayersPanel.ROW_SOURCE, "t-coarse")
	assert_bool(coarse_eye.is_button_disabled(0, 0)).is_true()
	# Every source eye of the terrain kind waits, the imagery eye does not.
	assert_bool(panel.row(LayersPanel.ROW_SOURCE, "t-cutting").is_button_disabled(0, 0)).is_true()
	assert_bool(panel.row(LayersPanel.ROW_SOURCE, "i-ortho").is_button_disabled(0, 0)).is_false()
	# A press while blocked calls nothing.
	var calls := _requests.count("source.update")
	panel.press_eye(panel.row(LayersPanel.ROW_SOURCE, "t-coarse"))
	assert_int(_requests.count("source.update")).is_equal(calls)
	# The reply arrives; the list then shows the new flag. The terrain has not listed the new revision yet, so the eyes stay blocked.
	_replies["source.list"] = _res({"sources": updated})
	_gate[0] = true
	await _settle()
	assert_bool(panel.is_pending("t-coarse")).is_true()
	assert_str(_eye_tip(panel.row(LayersPanel.ROW_SOURCE, "t-coarse"))).is_equal("Show")
	assert_bool(panel.row(LayersPanel.ROW_SOURCE, "t-coarse").is_button_disabled(0, 0)).is_true()
	assert_array(Array(_statuses)).contains(["Updating terrain…"])


func test_a_terrain_listing_with_the_old_revision_does_not_settle_and_a_new_one_does() -> void:
	_seed_fixture()
	var panel := await _make_panel()
	var updated := _fixture_sources()
	updated[0]["shown"] = false
	_held_reply = _res(updated[0])
	_replies["source.update"] = Callable(self, "_held")
	_replies["source.list"] = _res({"sources": updated})
	panel.press_eye(panel.row(LayersPanel.ROW_SOURCE, "t-coarse"))
	_gate[0] = true
	await _settle()
	assert_bool(panel.is_pending("t-coarse")).is_true()
	# No field is bound, so the revision the eyes start from is -1: a listing that still says -1 leaves them blocked.
	EventBus.terrain_listed.emit(-1, 0)
	assert_bool(panel.is_pending("t-coarse")).is_true()
	assert_bool(panel.row(LayersPanel.ROW_SOURCE, "t-coarse").is_button_disabled(0, 0)).is_true()
	EventBus.terrain_listed.emit(4, 0)
	assert_bool(panel.is_pending("t-coarse")).is_false()
	await _settle()
	assert_bool(panel.row(LayersPanel.ROW_SOURCE, "t-coarse").is_button_disabled(0, 0)).is_false()
	# t-cutting is unavailable, so its eye stays disabled while the terrain settles (T-156 B2, F60).
	assert_bool(panel.row(LayersPanel.ROW_SOURCE, "t-cutting").is_button_disabled(0, 0)).is_true()
	assert_str(_statuses[_statuses.size() - 1]).is_equal("")


func test_an_imagery_eye_settles_on_the_imagery_revision() -> void:
	_seed_fixture()
	var panel := await _make_panel()
	var updated := _fixture_sources()
	updated[2]["shown"] = false
	_held_reply = _res(updated[2])
	_replies["source.update"] = Callable(self, "_held")
	_replies["source.list"] = _res({"sources": updated})
	panel.press_eye(panel.row(LayersPanel.ROW_SOURCE, "i-ortho"))
	_gate[0] = true
	await _settle()
	assert_array(Array(_statuses)).contains(["Updating imagery…"])
	EventBus.terrain_listed.emit(9, -1)
	assert_bool(panel.is_pending("i-ortho")).is_true()
	EventBus.terrain_listed.emit(9, 2)
	assert_bool(panel.is_pending("i-ortho")).is_false()


func test_a_failed_update_keeps_the_row_and_says_why() -> void:
	_seed_fixture()
	var panel := await _make_panel()
	_replies["source.update"] = _err("E_BAD_PARAMS", "source is read-only")
	panel.press_eye(panel.row(LayersPanel.ROW_SOURCE, "i-ortho"))
	await _settle()
	assert_bool(panel.is_pending("i-ortho")).is_false()
	assert_str(_eye_tip(panel.row(LayersPanel.ROW_SOURCE, "i-ortho"))).is_equal("Hide")
	assert_bool(panel.row(LayersPanel.ROW_SOURCE, "i-ortho").is_button_disabled(0, 0)).is_false()
	assert_array(Array(_statuses)).contains(["Could not change “Synthetic orthophoto”: source is read-only"])


# --- the selection ----------------------------------------------------------------------------------------------

func test_select_row_selects_an_alignment_or_a_source_and_a_group_clears_it() -> void:
	_seed_fixture()
	var panel := await _make_panel()
	panel.select_row(panel.row(LayersPanel.ROW_ALIGNMENT, "al-1"))
	assert_bool(Session.selection().is_selected(SelectionState.KIND_ALIGNMENT, "al-1")).is_true()
	panel.select_row(panel.row(LayersPanel.ROW_SOURCE, "i-ortho"))
	assert_bool(Session.selection().is_selected(SelectionState.KIND_SOURCE, "i-ortho")).is_true()
	panel.select_row(_top_items(panel)[1])
	assert_str(String(Session.selection().kind())).is_equal("")


func test_a_selection_set_elsewhere_selects_the_row() -> void:
	_seed_fixture()
	var panel := await _make_panel()
	Session.selection().select(SelectionState.KIND_SOURCE, "t-cutting")
	await _settle()
	assert_object(panel.tree().get_selected()).is_equal(panel.row(LayersPanel.ROW_SOURCE, "t-cutting"))
	Session.selection().clear()
	await _settle()
	assert_object(panel.tree().get_selected()).is_null()


func test_after_a_rebuild_the_row_stays_selected_and_the_scroll_position_is_kept() -> void:
	var sources := _fixture_sources()
	for index in 40:
		sources.append(_source("i-extra-%d" % index, "imagery", "Extra aerial %d" % index))
	_replies["source.list"] = _res({"sources": sources})
	Session.fetch_sources()
	Session.set_import_coypu_result({"alignments": [_ALIGNMENT_1], "runs": []})
	var panel := await _make_panel(Vector2(300.0, 260.0))
	Session.selection().select(SelectionState.KIND_SOURCE, "i-extra-30")
	await _settle()
	var scroll: VScrollBar = null
	for child: Node in panel.tree().get_children(true):
		if child is VScrollBar:
			scroll = child
	assert_object(scroll).is_not_null()
	scroll.value = 120.0
	await _settle()
	var at := scroll.value
	# A position clamped to 0 would survive a rebuild for the wrong reason, so the scroll is first shown to be away from the top.
	assert_float(at).is_greater(0.0)
	EventBus.layers_changed.emit()
	await _settle()
	assert_float(scroll.value).is_equal(at)
	assert_object(panel.tree().get_selected()).is_equal(panel.row(LayersPanel.ROW_SOURCE, "i-extra-30"))


# --- the context menu and the removal ----------------------------------------------------------------------------

func test_the_context_menu_opens_for_a_source_row_only() -> void:
	_seed_fixture()
	var panel := await _make_panel()
	var menu := panel.context_menu()
	panel.open_context_menu(panel.row(LayersPanel.ROW_ALIGNMENT, "al-1"), Vector2(20.0, 20.0))
	assert_bool(menu.visible).is_false()
	panel.open_context_menu(_top_items(panel)[1], Vector2(20.0, 20.0))
	assert_bool(menu.visible).is_false()
	panel.open_context_menu(panel.row(LayersPanel.ROW_SOURCE, "t-coarse"), Vector2(20.0, 20.0))
	assert_bool(menu.visible).is_true()
	# "Changes…" is listed (T-156 B1) but disabled while the source has no change report; a terrain source has no Re-import… of its files.
	assert_int(menu.item_count).is_equal(2)
	assert_str(menu.get_item_text(0)).is_equal("Remove from project…")
	assert_str(menu.get_item_text(1)).is_equal("Changes…")
	assert_bool(menu.is_item_disabled(1)).is_true()
	# The standalone menu does not activate an accelerator, so none is shown (Delete removes the row's source through the shell).
	assert_int(menu.get_item_accelerator(0)).is_equal(0)
	menu.hide()


func test_choosing_the_remove_item_asks_for_that_source() -> void:
	_seed_fixture()
	var panel := await _make_panel()
	panel.remove_requested.connect(_record_removal)
	panel.open_context_menu(panel.row(LayersPanel.ROW_SOURCE, "i-ortho"), Vector2(20.0, 20.0))
	panel.context_menu().id_pressed.emit(0)
	panel.remove_requested.disconnect(_record_removal)
	assert_array(Array(_removed)).contains_exactly(["i-ortho"])
	panel.context_menu().hide()


func test_the_empty_state_hint_shows_with_no_alignment_and_no_source() -> void:
	_replies["source.list"] = _res({"sources": []})
	Session.fetch_sources()
	Session.set_import_coypu_result({"alignments": [], "runs": []})
	var panel := await _make_panel()
	assert_bool(panel.hint_label().visible).is_true()
	assert_str(panel.hint_label().text).is_equal("Nothing to show yet. Open a COYPU run, or import terrain and imagery with Import… on the Project tab.")
	Session.set_import_coypu_result({"alignments": [_ALIGNMENT_1], "runs": []})
	await _settle()
	assert_bool(panel.hint_label().visible).is_false()
	Session.set_import_coypu_result({"alignments": [], "runs": []})
	_replies["source.list"] = _res({"sources": [_source("i-ortho", "imagery", "Synthetic orthophoto")]})
	Session.fetch_sources()
	await _settle()
	assert_bool(panel.hint_label().visible).is_false()


## T-162: the tree takes the keyboard focus (Tab reaches it, and the arrows select rows); its scroll bars, internal children, take none.
func test_the_tree_is_reachable_by_tab_and_its_scroll_bars_take_no_keyboard_focus() -> void:
	_seed_fixture()
	var panel := await _make_panel()
	assert_int(panel.tree().focus_mode).is_equal(Control.FOCUS_ALL)
	for child: Node in panel.tree().get_children(true):
		if child is Control:
			assert_int((child as Control).focus_mode).append_failure_message("%s takes focus" % child.name).is_equal(Control.FOCUS_NONE)


## T-162 (a live walkthrough found it): a choice of a layer row clears the selection, and the rebuild that follows keeps the highlight on
## that row, so the next Down moves on from it instead of starting again at the first row.
func test_a_choice_of_a_layer_row_keeps_the_highlight_and_the_next_down_moves_on() -> void:
	_seed_fixture()
	var panel := await _make_panel()
	panel.tree().grab_focus()
	await _settle()
	panel.tree().set_selected(panel.row(LayersPanel.ROW_LAYER, "terrain"), 0)
	await _settle()
	var chosen := panel.tree().get_selected()
	assert_object(chosen).append_failure_message("the layer row lost its highlight").is_not_null()
	assert_str(String(chosen.get_metadata(0).get("id", ""))).is_equal("terrain")
	_tap(KEY_DOWN)
	await _settle()
	var moved := panel.tree().get_selected()
	assert_object(moved).append_failure_message("Down after a layer row selected nothing").is_not_null()
	assert_str(String(moved.get_metadata(0).get("id", ""))).append_failure_message("Down did not move on from the layer row").is_not_equal("terrain")


# --- the shell: removal, Delete, Ctrl+Shift+D, focus ------------------------------------------------------------

## The shell in a host of `size`, the window the shell fills, as in the timeline tests.
func _make_shell(size: Vector2 = Vector2(1600.0, 900.0)) -> UiShell:
	get_window().size = Vector2i(size)
	var host := Control.new()
	host.set_anchors_preset(Control.PRESET_TOP_LEFT)
	host.size = size
	add_child(host)
	auto_free(host)
	var shell := (load(_SHELL_SCENE) as PackedScene).instantiate() as UiShell
	host.add_child(shell)
	_shell = shell
	await _settle()
	return shell


func _key(keycode: Key, shift: bool = false, ctrl: bool = false, pressed: bool = true, echo: bool = false) -> InputEventKey:
	var event := InputEventKey.new()
	event.keycode = keycode
	event.physical_keycode = keycode
	event.pressed = pressed
	event.shift_pressed = shift
	event.ctrl_pressed = ctrl
	event.echo = echo
	return event


func _tap(keycode: Key, shift: bool = false, ctrl: bool = false) -> void:
	get_viewport().push_input(_key(keycode, shift, ctrl))


## Presses and releases `button` at `at` the way the OS delivers them: the pointer is warped there, then the motion, the press and the
## release go through Input.parse_input_event. So the Tree itself emits its item_mouse_selected and button_clicked, at the point of the
## press, and the focus and the signal path are the real ones. Nothing emits the Tree's signals by hand (T-142 review decision 1).
func _click_at(at: Vector2, button: MouseButton = MOUSE_BUTTON_LEFT) -> void:
	Input.warp_mouse(at)
	await get_tree().process_frame
	await get_tree().process_frame
	var motion := InputEventMouseMotion.new()
	motion.position = at
	motion.global_position = at
	Input.parse_input_event(motion)
	await get_tree().process_frame
	var press := InputEventMouseButton.new()
	press.button_index = button
	press.pressed = true
	press.position = at
	press.global_position = at
	Input.parse_input_event(press)
	await get_tree().process_frame
	var release := InputEventMouseButton.new()
	release.button_index = button
	release.pressed = false
	release.position = at
	release.global_position = at
	Input.parse_input_event(release)
	await _settle()


## Sends one key press and its release through Input.parse_input_event, as the keyboard does.
func _send_key(keycode: Key) -> void:
	var press := _key(keycode)
	Input.parse_input_event(press)
	await get_tree().process_frame
	var release := _key(keycode)
	release.pressed = false
	Input.parse_input_event(release)
	await _settle()


## The centre of a row's text, in the tree's own coordinates.
func _row_local(panel: LayersPanel, item: TreeItem) -> Vector2:
	return panel.tree().get_item_area_rect(item, 0).get_center()


## A point on a row's eye, in the tree's own coordinates: the first point from the right of the row at which the tree itself
## reports the eye button of this row. (-1, -1) when the row has no eye in view.
func _eye_local(panel: LayersPanel, item: TreeItem) -> Vector2:
	var tree := panel.tree()
	var area := tree.get_item_area_rect(item, 0)
	var y := int(area.get_center().y)
	for x in range(int(tree.size.x) - 1, int(area.position.x), -1):
		var local := Vector2i(x, y)
		if tree.get_item_at_position(local) == item and tree.get_button_id_at_position(local) == LayersPanel.EYE_BUTTON_ID:
			return Vector2(local)
	return Vector2(-1.0, -1.0)


## A click on a row's text, with `button` (left by default), through [method _click_at].
func _click_row(panel: LayersPanel, item: TreeItem, button: MouseButton = MOUSE_BUTTON_LEFT) -> void:
	var local := _row_local(panel, item)
	await _click_at(panel.tree().get_global_rect().position + local, button)


## A left click on a row's eye, through [method _click_at]: the Tree reports the eye's button at the point of the press.
func _click_eye(panel: LayersPanel, item: TreeItem) -> void:
	var local := _eye_local(panel, item)
	assert_bool(local.x >= 0.0).append_failure_message("the tree reports no eye at the row").is_true()
	await _click_at(panel.tree().get_global_rect().position + local)


## A run of the canned table, bound to a controller that is in the tree, paused at 0 s.
func _bound_controller() -> PlaybackController:
	var controller := PlaybackController.new()
	add_child(controller)
	auto_free(controller)
	var node := TrainsetNode.build({"trainset_id": "layers_test_trainset", "cars": []})
	auto_free(node)
	var table_envelope := IpcEnvelope.new()
	table_envelope.result = {"alignment_id": "layers_test_line", "row_count": 0, "station_start": 0.0, "station_end": 40.0}
	table_envelope.blobs = {}
	var run_envelope := IpcEnvelope.new()
	run_envelope.result = {"run_id": _RUN_ID, "dt": 1.0, "row_count": 5, "duration_s": 4.0, "direction": 1, "stops": []}
	run_envelope.blobs = {
		"station": PackedFloat32Array([0.0, 10.0, 20.0, 30.0, 40.0]),
		"speed": PackedFloat32Array([10.0, 10.0, 10.0, 10.0, 10.0]),
		"accel": PackedFloat32Array([0.0, 0.0, 0.0, 0.0, 0.0]),
	}
	controller.bind(AlignmentTable.from_envelope(table_envelope), RunTable.from_envelope(run_envelope), node, TimelineState.new())
	return controller


func _entries_for_the_sources_button() -> Array[Dictionary]:
	var entries: Array[Dictionary] = [{"source_id": "a", "kind": "terrain", "name": "T", "attribution": "A", "notices": PackedStringArray()}]
	return entries


func test_choosing_remove_from_the_menu_asks_with_the_source_name() -> void:
	var shell := await _make_shell()
	_seed_fixture()
	await _settle()
	var panel := shell.layers_panel()
	panel.open_context_menu(panel.row(LayersPanel.ROW_SOURCE, "t-cutting"), Vector2(40.0, 40.0))
	panel.context_menu().id_pressed.emit(0)
	await _settle()
	assert_bool(shell.remove_source_dialog().visible).is_true()
	assert_str(shell.remove_source_dialog().dialog_text).contains("Remove “Synthetic cutting” from the project?")
	assert_str(shell.remove_source_dialog().title).is_equal("Remove source")
	assert_str(shell.remove_source_dialog().ok_button_text).is_equal("Remove")
	shell.close_dialogs()


func test_confirming_removes_the_source_and_the_status_says_so() -> void:
	var shell := await _make_shell()
	_seed_fixture()
	await _settle()
	_replies["source.remove"] = _res({"source_id": "t-cutting", "kind": "terrain"})
	_replies["source.list"] = _res({"sources": [_source("t-coarse", "terrain", "Synthetic coarse surface", {"surface_model": true})]})
	shell.request_remove_source("t-cutting")
	shell.remove_source_dialog().confirmed.emit()
	await _settle()
	assert_array(Array(_requests)).contains(["source.remove"])
	assert_str(shell.status_message_text()).is_equal("Removed “Synthetic cutting” from the project.")
	var names := PackedStringArray()
	for source: Dictionary in Session.sources():
		names.append(String(source["name"]))
	assert_array(Array(names)).is_equal(["Synthetic coarse surface"])


func test_cancelling_the_removal_sends_nothing() -> void:
	var shell := await _make_shell()
	_seed_fixture()
	await _settle()
	shell.request_remove_source("t-cutting")
	shell.remove_source_dialog().get_cancel_button().pressed.emit()
	await _settle()
	assert_bool(shell.remove_source_dialog().visible).is_false()
	assert_array(Array(_requests)).not_contains(["source.remove"])
	assert_int(Session.sources().size()).is_equal(5)


func test_a_refused_removal_gives_the_backend_message() -> void:
	var shell := await _make_shell()
	_seed_fixture()
	await _settle()
	_replies["source.remove"] = _err("E_NOT_FOUND", "no source 't-cutting'")
	shell.request_remove_source("t-cutting")
	shell.remove_source_dialog().confirmed.emit()
	await _settle()
	assert_str(shell.status_message_text()).is_equal("no source 't-cutting'")


func test_delete_with_a_source_selected_asks_to_remove_it() -> void:
	var shell := await _make_shell()
	_seed_fixture()
	await _settle()
	Session.selection().select(SelectionState.KIND_SOURCE, "i-ortho")
	_tap(KEY_DELETE)
	await _settle()
	assert_bool(shell.remove_source_dialog().visible).is_true()
	assert_str(shell.remove_source_dialog().source_id()).is_equal("i-ortho")
	shell.close_dialogs()


func test_delete_with_nothing_or_an_alignment_selected_does_nothing() -> void:
	var shell := await _make_shell()
	_seed_fixture()
	await _settle()
	Session.selection().clear()
	_tap(KEY_DELETE)
	await _settle()
	assert_bool(shell.remove_source_dialog().visible).is_false()
	Session.selection().select(SelectionState.KIND_ALIGNMENT, "al-1")
	_tap(KEY_DELETE)
	await _settle()
	assert_bool(shell.remove_source_dialog().visible).is_false()


func test_delete_inside_a_line_edit_does_nothing() -> void:
	var shell := await _make_shell()
	_seed_fixture()
	var edit := LineEdit.new()
	shell.add_child(edit)
	auto_free(edit)
	await _settle()
	edit.grab_focus()
	await _settle()
	Session.selection().select(SelectionState.KIND_SOURCE, "i-ortho")
	_tap(KEY_DELETE)
	await _settle()
	assert_bool(shell.remove_source_dialog().visible).is_false()


func test_ctrl_shift_d_opens_the_data_sources_popover_and_the_button_says_so() -> void:
	var shell := await _make_shell()
	Session.set_data_sources(_entries_for_the_sources_button())
	await _settle()
	assert_bool(shell.attribution_button().visible).is_true()
	assert_bool(shell.attribution_button().tooltip_text.ends_with("(Ctrl+Shift+D)")).is_true()
	_tap(KEY_D, true, true)
	await _settle()
	assert_bool(shell.data_sources_popover().visible).is_true()


func test_ctrl_shift_d_does_nothing_without_a_source_in_view_or_with_a_dialog_open() -> void:
	var shell := await _make_shell()
	Session.set_data_sources([] as Array[Dictionary])
	await _settle()
	_tap(KEY_D, true, true)
	await _settle()
	assert_bool(shell.data_sources_popover().visible).is_false()
	Session.set_data_sources(_entries_for_the_sources_button())
	await _settle()
	shell.open_settings()
	await _settle()
	_tap(KEY_D, true, true)
	await _settle()
	assert_bool(shell.data_sources_popover().visible).is_false()
	shell.close_dialogs()


## T-162 guard, with the Layers panel populated: every focusable control of the shell lies in a focus region (text fields and windows are
## not walked), and each region's Tab cycle reaches each of its focusable controls.
func _focusable_outside_regions(node: Node, regions: FocusRegions, found: PackedStringArray) -> void:
	if node is Window or node is LineEdit or node is TextEdit or node is SpinBox:
		return
	if node is Control and (node as Control).focus_mode != Control.FOCUS_NONE and not _in_a_region(node, regions):
		found.append(String(node.get_path()))
	for child: Node in node.get_children(true):
		_focusable_outside_regions(child, regions, found)


func _in_a_region(node: Node, regions: FocusRegions) -> bool:
	for region: StringName in regions.names():
		var region_root := regions.root(region)
		if node == region_root or region_root.is_ancestor_of(node):
			return true
	return false


## The T-162 guard with the Layers panel populated: no focusable control outside the regions, and Tab reaches each control of the Layers
## region once (the tree, the opacity slider, and the rows' controls the tree holds).
func test_the_focus_guard_holds_with_the_layers_panel_populated() -> void:
	var shell := await _make_shell()
	_seed_fixture()
	Session.set_data_sources([{"source_id": "a", "kind": "terrain", "name": "T", "attribution": "A", "notices": PackedStringArray()}] as Array[Dictionary])
	await _settle()
	assert_int(_top_items(shell.layers_panel()).size()).is_equal(3)
	assert_bool(shell.attribution_button().visible).is_true()
	var regions := shell.focus_regions()
	var found := PackedStringArray()
	_focusable_outside_regions(shell, regions, found)
	assert_array(Array(found)).append_failure_message("focusable controls outside a region: %s" % ", ".join(found)).is_empty()
	var controls := regions.focusables(&"layers")
	assert_bool(controls.has(shell.layers_panel().tree())).is_true()
	assert_bool(controls.has(shell.layers_panel().opacity_slider())).is_true()
	regions.focus(&"layers")
	var reached: Array[Control] = []
	for step in controls.size():
		var owner := get_viewport().gui_get_focus_owner()
		if not reached.has(owner):
			reached.append(owner)
		regions.cycle(true)
	assert_int(reached.size()).append_failure_message("Tab reaches each Layers control once").is_equal(controls.size())
	shell.close_dialogs()


func test_the_layers_dock_holds_the_panel_and_hides_its_placeholder() -> void:
	var shell := await _make_shell()
	assert_bool(shell.panel(UiShell.PANEL_LAYERS).placeholder_label().visible).is_false()
	assert_bool(shell.layers_panel().is_inside_tree()).is_true()
	assert_bool(shell.panel(UiShell.PANEL_LAYERS).is_ancestor_of(shell.layers_panel())).is_true()


## T-162: a click on a row or an eye focuses the Layers region, so the transport keys wait there; a click on the view gives them back.
func test_after_clicks_on_a_row_and_an_eye_the_transport_keys_wait_until_the_view_is_clicked() -> void:
	var shell := await _make_shell()
	var controller := _bound_controller()
	shell.bind_playback(controller)
	_seed_fixture()
	var updated := _fixture_sources()
	updated[0]["shown"] = false
	_replies["source.update"] = _res(updated[0])
	_replies["source.list"] = _res({"sources": updated})
	await _settle()
	var panel := shell.layers_panel()
	await _click_row(panel, panel.row(LayersPanel.ROW_ALIGNMENT, "al-1"))
	assert_bool(Session.selection().is_selected(SelectionState.KIND_ALIGNMENT, "al-1")).is_true()
	assert_str(String(shell.focus_regions().current())).is_equal("layers")
	_tap(KEY_SPACE)
	await _settle()
	assert_bool(controller.is_playing()).append_failure_message("Space with Layers focused").is_false()
	_click_view(shell)
	await _settle()
	_tap(KEY_SPACE)
	await _settle()
	assert_bool(controller.is_playing()).is_true()
	var before_step := controller.time()
	_tap(KEY_RIGHT)
	await _settle()
	assert_float(controller.time()).is_greater(before_step)
	controller.pause()
	await _click_eye(panel, panel.row(LayersPanel.ROW_SOURCE, "t-coarse"))
	assert_array(Array(_requests)).contains(["source.update"])
	assert_str(String(shell.focus_regions().current())).is_equal("layers")
	_click_view(shell)
	await _settle()
	_tap(KEY_SPACE)
	await _settle()
	assert_bool(controller.is_playing()).is_true()
	controller.pause()
	assert_bool(shell.data_sources_popover().visible).is_false()


## A left click at the centre of the 3D view, as the pointer makes it (T-162).
func _click_view(shell: UiShell) -> void:
	var at := shell.view_rect().get_center()
	var press := InputEventMouseButton.new()
	press.button_index = MOUSE_BUTTON_LEFT
	press.pressed = true
	press.position = at
	press.global_position = at
	get_viewport().push_input(press)
	var release := InputEventMouseButton.new()
	release.button_index = MOUSE_BUTTON_LEFT
	release.pressed = false
	release.position = at
	release.global_position = at
	get_viewport().push_input(release)


## Replies a `source.update` from the fixture: the source the params name, with the flag they ask for.
func _echo_update(params: Dictionary) -> IpcEnvelope:
	for source: Dictionary in _fixture_sources():
		if String(source["id"]) == String(params["source_id"]):
			source["shown"] = params["shown"]
			return _res(source)
	return _err("E_NOT_FOUND", "no source '%s'" % String(params["source_id"]))


## Waits until the source's shown change is settled, for at most `timeout_ms`. True when it is settled.
func _wait_until_clear(panel: LayersPanel, source_id: String, timeout_ms: int) -> bool:
	var started := Time.get_ticks_msec()
	while panel.is_pending(source_id):
		if Time.get_ticks_msec() - started > timeout_ms:
			return false
		await get_tree().process_frame
	return true


# --- real input and the Tree's own signals (T-142 review decision 1) --------------------------------------------

func test_real_clicks_select_a_source_an_alignment_and_a_group_and_the_highlight_follows() -> void:
	# The run pushes no engine error: report/godot/push_error would fail it if a rebuild had refused to clear the tree in the click.
	_seed_fixture()
	var panel := await _make_panel()
	await _click_row(panel, panel.row(LayersPanel.ROW_SOURCE, "i-ortho"))
	assert_bool(Session.selection().is_selected(SelectionState.KIND_SOURCE, "i-ortho")).is_true()
	assert_object(panel.tree().get_selected()).is_equal(panel.row(LayersPanel.ROW_SOURCE, "i-ortho"))
	await _click_row(panel, panel.row(LayersPanel.ROW_ALIGNMENT, "al-1"))
	assert_bool(Session.selection().is_selected(SelectionState.KIND_ALIGNMENT, "al-1")).is_true()
	assert_object(panel.tree().get_selected()).is_equal(panel.row(LayersPanel.ROW_ALIGNMENT, "al-1"))
	await _click_row(panel, panel.row(LayersPanel.ROW_LAYER, "terrain"))
	assert_str(String(Session.selection().kind())).is_equal("")
	assert_object(panel.tree().get_selected()).is_null()


func test_real_clicks_on_the_eyes_flip_a_group_and_start_a_source_change() -> void:
	_seed_fixture()
	var panel := await _make_panel()
	_replies["source.update"] = Callable(self, "_echo_update")
	_replies["source.list"] = _res({"sources": _fixture_sources()})
	await _click_eye(panel, panel.row(LayersPanel.ROW_LAYER, "terrain"))
	assert_bool(Session.layers().is_visible("terrain")).is_false()
	assert_str(_eye_tip(panel.row(LayersPanel.ROW_LAYER, "terrain"))).is_equal("Show")
	await _click_eye(panel, panel.row(LayersPanel.ROW_SOURCE, "i-ortho"))
	assert_array(Array(_requests)).contains(["source.update"])
	assert_bool(bool(_params["source.update"]["shown"])).is_false()
	assert_bool(panel.is_pending("i-ortho")).is_true()


## T-314: the scans' group holds the scan and a row for each class; the scan's eye changes the source, a class's eye its layer.
func test_a_scan_and_its_classes_are_rows_with_their_eyes() -> void:
	var scan := _source("p-scan", "pointcloud", "Platform")
	_replies["source.list"] = _res({"sources": [scan]})
	_replies["source.update"] = func(params: Dictionary) -> IpcEnvelope: return _res(scan.merged({"shown": params["shown"]}, true))
	Session.fetch_sources()
	Session.layers().define("pointcloud", "Point clouds")
	Session.layers().define("pointcloud.10", "10 Rail")
	var panel := await _make_panel()
	var group := panel.row(LayersPanel.ROW_LAYER, "pointcloud")
	assert_object(group).is_not_null()
	assert_object(panel.row(LayersPanel.ROW_SOURCE, "p-scan").get_parent()).is_equal(group)
	var rail := panel.row(LayersPanel.ROW_LAYER, "pointcloud.10")
	assert_object(rail).is_not_null()
	assert_object(rail.get_parent()).is_equal(panel.row(LayersPanel.ROW_SOURCE, "p-scan"))
	assert_str(rail.get_tooltip_text(0)).is_equal("10 Rail")
	await _click_eye(panel, rail)
	assert_bool(Session.layers().is_visible("pointcloud.10")).is_false()
	assert_bool(Session.layers().is_visible("pointcloud")).is_true()
	await _click_eye(panel, panel.row(LayersPanel.ROW_SOURCE, "p-scan"))
	assert_bool(bool(_params["source.update"]["shown"])).is_false()
	# with a second scan the class belongs to both, so it stands beside them
	_replies["source.list"] = _res({"sources": [scan, _source("p-other", "pointcloud", "Tunnel")]})
	await Session.fetch_sources()
	await get_tree().process_frame
	await get_tree().process_frame
	assert_object(panel.row(LayersPanel.ROW_LAYER, "pointcloud.10").get_parent()).is_equal(panel.row(LayersPanel.ROW_LAYER, "pointcloud"))
	Session.layers().undefine("pointcloud.10")
	Session.layers().undefine("pointcloud")


## T-319: a photogrammetric mesh is a row with an eye, and while it is selected its opacity has the slider an imagery source has.
func test_a_photogrammetric_mesh_has_an_eye_and_an_opacity() -> void:
	var mesh := _source("p-mesh", "reality_mesh", "Yard").merged({"opacity": 1.0}, true)
	_replies["source.list"] = _res({"sources": [mesh]})
	_replies["source.update"] = func(params: Dictionary) -> IpcEnvelope: return _res(mesh.merged(params, true))
	Session.fetch_sources()
	Session.layers().define("reality_mesh", "Photogrammetric meshes")
	var panel := await _make_panel()
	var row := panel.row(LayersPanel.ROW_SOURCE, "p-mesh")
	assert_object(row.get_parent()).is_equal(panel.row(LayersPanel.ROW_LAYER, "reality_mesh"))
	await _click_row(panel, row, MOUSE_BUTTON_LEFT)
	assert_str(panel.imagery_opacity_source()).is_equal("p-mesh")
	assert_str((panel.find_child("ImageryOpacityLabel", true, false) as Label).text).is_equal("Mesh opacity")
	assert_str(panel.imagery_opacity_slider().tooltip_text).is_equal("How opaque 'Yard' is drawn; less shows the design inside it")
	panel.imagery_opacity_slider().value = 40.0
	await panel.commit_imagery_opacity()
	assert_float(float(_params["source.update"]["opacity"])).is_equal_approx(0.4, 1e-6)
	await _click_eye(panel, panel.row(LayersPanel.ROW_SOURCE, "p-mesh"))
	assert_bool(bool(_params["source.update"]["shown"])).is_false()
	Session.layers().undefine("reality_mesh")


func test_a_real_right_click_selects_the_row_and_a_source_opens_the_menu() -> void:
	_seed_fixture()
	var panel := await _make_panel()
	await _click_row(panel, panel.row(LayersPanel.ROW_SOURCE, "t-cutting"), MOUSE_BUTTON_RIGHT)
	assert_bool(Session.selection().is_selected(SelectionState.KIND_SOURCE, "t-cutting")).is_true()
	assert_object(panel.tree().get_selected()).is_equal(panel.row(LayersPanel.ROW_SOURCE, "t-cutting"))
	assert_bool(panel.context_menu().visible).is_true()
	panel.context_menu().hide()
	await _click_row(panel, panel.row(LayersPanel.ROW_LAYER, "track"), MOUSE_BUTTON_RIGHT)
	assert_str(String(Session.selection().kind())).is_equal("")
	assert_object(panel.tree().get_selected()).is_null()
	assert_bool(panel.context_menu().visible).is_false()


# --- the theme and the polish (review decisions 2, 7 and 9) -----------------------------------------------------

func test_a_theme_switch_redraws_the_eye_tint_and_the_dimmed_colour() -> void:
	_seed_fixture()
	var panel := await _make_panel()
	var host := panel.get_parent() as Control
	var sandbox := load(_SANDBOX_THEME) as Theme
	host.theme = sandbox
	await _settle()
	assert_that(panel.row(LayersPanel.ROW_SOURCE, "i-hidden").get_custom_color(0)).is_equal(sandbox.get_color("dimmed", "LayersPanel"))
	assert_that(panel.row(LayersPanel.ROW_SOURCE, "i-hidden").get_button_color(0, 0)).is_equal(sandbox.get_color("font_color", "Tree"))
	var engineering := load(_THEME) as Theme
	host.theme = engineering
	await _settle()
	assert_that(panel.row(LayersPanel.ROW_SOURCE, "i-hidden").get_custom_color(0)).is_equal(engineering.get_color("dimmed", "LayersPanel"))
	assert_that(panel.row(LayersPanel.ROW_SOURCE, "i-hidden").get_button_color(0, 0)).is_equal(engineering.get_color("font_color", "Tree"))


func test_the_group_rows_take_the_theme_font_and_the_tree_draws_no_guides() -> void:
	_seed_fixture()
	var panel := await _make_panel()
	assert_object(panel.row(LayersPanel.ROW_LAYER, "track").get_custom_font(0)).is_not_null()
	assert_int(panel.tree().get_theme_constant("draw_guides")).is_equal(0)


func test_a_source_tooltip_carries_its_full_state_one_item_per_line() -> void:
	_replies["source.list"] = _res({"sources": [
		_source("t-coarse", "terrain", "Synthetic coarse surface", {"surface_model": true, "resolution_m": 30.0}),
		_source("t-upper", "terrain", "Synthetic upper cut", {"shown": false, "resolution_m": 2.0}),
		_source("i-ortho", "imagery", "Synthetic orthophoto"),
		_source("i-aerial", "imagery", "Synthetic aerial", {"shown": false}),
	]})
	Session.fetch_sources()
	Session.set_import_coypu_result({"alignments": [_ALIGNMENT_1], "runs": []})
	var panel := await _make_panel()
	assert_str(panel.row(LayersPanel.ROW_SOURCE, "t-coarse").get_tooltip_text(0)).is_equal(
		"Synthetic coarse surface\nSurface model\nResolution 30.00 m")
	assert_str(panel.row(LayersPanel.ROW_SOURCE, "t-upper").get_tooltip_text(0)).is_equal(
		"Synthetic upper cut\nResolution 2.00 m\nHidden: left out of the terrain and the ground profile")
	assert_str(panel.row(LayersPanel.ROW_SOURCE, "i-ortho").get_tooltip_text(0)).is_equal("Synthetic orthophoto")
	assert_str(panel.row(LayersPanel.ROW_SOURCE, "i-aerial").get_tooltip_text(0)).is_equal(
		"Synthetic aerial\nHidden: left out of the draping")
	assert_str(panel.row(LayersPanel.ROW_ALIGNMENT, "al-1").get_tooltip_text(0)).is_equal(
		"Kralupy line\nkm 0.000 – km 18.185 · 18184.97 m")


# --- the pending logic (review decision 8) ------------------------------------------------------------------------

func test_a_shown_change_the_backend_did_not_make_settles_at_once() -> void:
	_seed_fixture()
	var panel := await _make_panel()
	# The reply says the flag is what it was before the click: no terrain was built, so there is no revision to wait for.
	_replies["source.update"] = _res(_fixture_sources()[0])
	_replies["source.list"] = _res({"sources": _fixture_sources()})
	panel.press_eye(panel.row(LayersPanel.ROW_SOURCE, "t-coarse"))
	await _settle()
	assert_bool(panel.is_pending("t-coarse")).is_false()
	assert_array(Array(_statuses)).not_contains(["Updating terrain…"])


func test_an_entry_whose_call_is_in_flight_is_not_settled_by_a_listing() -> void:
	_seed_fixture()
	var panel := await _make_panel()
	var updated := _fixture_sources()
	updated[0]["shown"] = false
	_held_reply = _res(updated[0])
	_replies["source.update"] = Callable(self, "_held")
	_replies["source.list"] = _res({"sources": updated})
	panel.press_eye(panel.row(LayersPanel.ROW_SOURCE, "t-coarse"))
	await _settle()
	assert_bool(panel.is_pending("t-coarse")).is_true()
	# A listing while the call is still in flight is not the change's revision: the entry keeps waiting.
	EventBus.terrain_listed.emit(7, -1)
	assert_bool(panel.is_pending("t-coarse")).is_true()
	_gate[0] = true
	await _settle()
	assert_bool(panel.is_pending("t-coarse")).is_true()
	EventBus.terrain_listed.emit(8, -1)
	assert_bool(panel.is_pending("t-coarse")).is_false()


func test_one_kind_settling_leaves_the_other_waiting_and_the_status_names_it() -> void:
	_seed_fixture()
	var panel := await _make_panel()
	_replies["source.update"] = Callable(self, "_echo_update")
	_replies["source.list"] = _res({"sources": _fixture_sources()})
	panel.press_eye(panel.row(LayersPanel.ROW_SOURCE, "t-coarse"))
	await _settle()
	panel.press_eye(panel.row(LayersPanel.ROW_SOURCE, "i-ortho"))
	await _settle()
	assert_bool(panel.is_pending("t-coarse")).is_true()
	assert_bool(panel.is_pending("i-ortho")).is_true()
	EventBus.terrain_listed.emit(5, -1)
	assert_bool(panel.is_pending("t-coarse")).is_false()
	assert_bool(panel.is_pending("i-ortho")).is_true()
	assert_str(_statuses[_statuses.size() - 1]).is_equal("Updating imagery…")


func test_a_project_change_settles_the_pending_changes_and_clears_the_status() -> void:
	_seed_fixture()
	var panel := await _make_panel()
	_replies["source.update"] = Callable(self, "_echo_update")
	_replies["source.list"] = _res({"sources": _fixture_sources()})
	panel.press_eye(panel.row(LayersPanel.ROW_SOURCE, "t-coarse"))
	await _settle()
	assert_bool(panel.is_pending("t-coarse")).is_true()
	EventBus.project_changed.emit()
	await _settle()
	assert_bool(panel.is_pending("t-coarse")).is_false()
	assert_str(_statuses[_statuses.size() - 1]).is_equal("")
	assert_bool(panel.row(LayersPanel.ROW_SOURCE, "t-coarse").is_button_disabled(0, 0)).is_false()


func test_a_pending_change_times_out_without_a_listing() -> void:
	_seed_fixture()
	var panel := await _make_panel()
	panel.pending_timeout_s = 0.5
	_replies["source.update"] = Callable(self, "_echo_update")
	_replies["source.list"] = _res({"sources": _fixture_sources()})
	panel.press_eye(panel.row(LayersPanel.ROW_SOURCE, "t-coarse"))
	await _settle()
	assert_bool(panel.is_pending("t-coarse")).is_true()
	assert_bool(await _wait_until_clear(panel, "t-coarse", 10000)).is_true()
	await _settle()
	assert_bool(panel.row(LayersPanel.ROW_SOURCE, "t-coarse").is_button_disabled(0, 0)).is_false()


func test_the_eyes_wait_for_the_bound_fields_own_revision() -> void:
	_seed_fixture()
	var panel := await _make_panel()
	var field := TerrainField.new()
	auto_free(field)
	field.set("_revision", 4)
	field.set("_imagery_revision", 2)
	panel.bind_terrain_field(field)
	_replies["source.update"] = Callable(self, "_echo_update")
	_replies["source.list"] = _res({"sources": _fixture_sources()})
	panel.press_eye(panel.row(LayersPanel.ROW_SOURCE, "t-coarse"))
	await _settle()
	assert_bool(panel.is_pending("t-coarse")).is_true()
	# The revision the field started from: a listing that still says it leaves the eyes waiting.
	EventBus.terrain_listed.emit(4, 2)
	assert_bool(panel.is_pending("t-coarse")).is_true()
	EventBus.terrain_listed.emit(5, 2)
	assert_bool(panel.is_pending("t-coarse")).is_false()
	panel.bind_terrain_field(null)


func test_ctrl_shift_d_through_the_shell_key_path_opens_nothing_with_the_settings_dialog_open() -> void:
	var shell := await _make_shell()
	Session.set_data_sources(_entries_for_the_sources_button())
	await _settle()
	shell.open_settings()
	await _settle()
	assert_bool(shell.settings_dialog().visible).is_true()
	# The modal dialog would swallow the synthetic key, so the shell's own key path is called directly.
	shell._unhandled_key_input(_key(KEY_D, true, true))
	await _settle()
	assert_bool(shell.data_sources_popover().visible).is_false()
	shell.close_dialogs()


# --- the keys and the removal dialog (review decisions 4, 5 and 9) -----------------------------------------------

func test_delete_while_the_remove_dialog_is_open_does_not_ask_again() -> void:
	var shell := await _make_shell()
	_seed_fixture()
	await _settle()
	shell.request_remove_source("t-cutting")
	await _settle()
	Session.selection().select(SelectionState.KIND_SOURCE, "i-ortho")
	_tap(KEY_DELETE)
	# A modal dialog takes the synthetic key before the shell sees it, so the shell's own key path is called as well.
	shell._unhandled_key_input(_key(KEY_DELETE))
	await _settle()
	assert_str(shell.remove_source_dialog().source_id()).is_equal("t-cutting")
	shell.close_dialogs()


func test_delete_and_ctrl_shift_d_do_nothing_while_the_context_menu_is_open() -> void:
	var shell := await _make_shell()
	_seed_fixture()
	Session.set_data_sources(_entries_for_the_sources_button())
	await _settle()
	var panel := shell.layers_panel()
	panel.open_context_menu(panel.row(LayersPanel.ROW_SOURCE, "t-cutting"), Vector2(40.0, 40.0))
	await _settle()
	assert_bool(panel.context_menu().visible).is_true()
	Session.selection().select(SelectionState.KIND_SOURCE, "i-ortho")
	_tap(KEY_DELETE)
	shell._unhandled_key_input(_key(KEY_DELETE))
	await _settle()
	assert_bool(shell.remove_source_dialog().visible).is_false()
	_tap(KEY_D, true, true)
	shell._unhandled_key_input(_key(KEY_D, true, true))
	await _settle()
	assert_bool(shell.data_sources_popover().visible).is_false()
	panel.context_menu().hide()


func test_the_removal_dialog_has_cancel_focused_and_enter_cancels_it() -> void:
	var shell := await _make_shell()
	_seed_fixture()
	await _settle()
	_replies["source.remove"] = _res({"source_id": "t-cutting", "kind": "terrain"})
	shell.request_remove_source("t-cutting")
	await _settle()
	var dialog := shell.remove_source_dialog()
	assert_bool(dialog.visible).is_true()
	assert_bool(dialog.get_cancel_button().has_focus()).is_true()
	await _send_key(KEY_ENTER)
	assert_bool(dialog.visible).is_false()
	assert_array(Array(_requests)).not_contains(["source.remove"])
	assert_int(Session.sources().size()).is_equal(5)


func test_delete_with_a_selected_source_that_is_not_listed_is_not_consumed() -> void:
	var shell := await _make_shell()
	_seed_fixture()
	await _settle()
	Session.selection().select(SelectionState.KIND_SOURCE, "gone-source")
	assert_bool(shell._source_key(_key(KEY_DELETE))).is_false()
	await _settle()
	assert_bool(shell.remove_source_dialog().visible).is_false()
	Session.selection().select(SelectionState.KIND_SOURCE, "i-ortho")
	assert_bool(shell._source_key(_key(KEY_DELETE))).is_true()
	assert_str(shell.remove_source_dialog().source_id()).is_equal("i-ortho")
	shell.close_dialogs()


## The highlight the Tree should show: the selected alignment's or source's row, or none (the selection is the truth, T-142 review).
func _expected_highlight(panel: LayersPanel) -> TreeItem:
	var selection := Session.selection()
	if selection.kind() == SelectionState.KIND_ALIGNMENT:
		return panel.row(LayersPanel.ROW_ALIGNMENT, selection.id())
	if selection.kind() == SelectionState.KIND_SOURCE:
		return panel.row(LayersPanel.ROW_SOURCE, selection.id())
	return null


func test_a_real_left_click_on_a_group_row_with_nothing_selected_leaves_no_highlight() -> void:
	_seed_fixture()
	var panel := await _make_panel()
	Session.selection().clear()
	await _settle()
	# The Tree highlights the group row it selected itself; with no selection change, only the click's own rebuild takes it back.
	await _click_row(panel, panel.row(LayersPanel.ROW_LAYER, "terrain"))
	assert_str(String(Session.selection().kind())).is_equal("")
	assert_bool(panel.tree().get_selected() == _expected_highlight(panel)).is_true()
	assert_object(panel.tree().get_selected()).is_null()


func test_a_real_right_click_on_the_selected_row_keeps_the_highlight_at_the_selection() -> void:
	_seed_fixture()
	var panel := await _make_panel()
	Session.selection().select(SelectionState.KIND_SOURCE, "i-ortho")
	await _settle()
	await _click_row(panel, panel.row(LayersPanel.ROW_SOURCE, "i-ortho"), MOUSE_BUTTON_RIGHT)
	assert_bool(Session.selection().is_selected(SelectionState.KIND_SOURCE, "i-ortho")).is_true()
	assert_bool(panel.tree().get_selected() == _expected_highlight(panel)).is_true()
	assert_object(panel.tree().get_selected()).is_equal(panel.row(LayersPanel.ROW_SOURCE, "i-ortho"))
	panel.context_menu().hide()


# --- T-144 B: the terrain opacity slider, with real input ---------------------------------------------------------------------------------

## The slider sits under the tree, takes the keyboard focus for Tab (T-162), runs 0 to 100 in steps of 5, and shows the layer's opacity.
func test_the_opacity_slider_sits_under_the_tree_and_is_reachable_by_tab() -> void:
	Session.layers().set_opacity("terrain", 0.5)
	var panel: LayersPanel = await _make_panel()
	var slider := panel.opacity_slider()
	assert_int(slider.focus_mode).is_equal(Control.FOCUS_ALL)
	assert_float(slider.min_value).is_equal_approx(0.0, 1e-6)
	assert_float(slider.max_value).is_equal_approx(100.0, 1e-6)
	assert_float(slider.step).is_equal_approx(5.0, 1e-6)
	assert_float(slider.value).is_equal_approx(50.0, 1e-6)
	assert_bool(slider.get_parent().get_index() > panel.tree().get_index()).is_true()
	assert_str(slider.tooltip_text).is_equal("Terrain opacity")


## A real drag along the slider writes the Terrain layer's opacity, and the drag's end saves it to the user's settings. Dragged to zero,
## the terrain field is hidden; dragged back, it shows again. The field's own visibility is read after its layer changes.
func test_dragging_the_opacity_slider_writes_the_layer_saves_it_and_hides_the_terrain_at_zero() -> void:
	var path := "user://t144b_slider_%d.cfg" % Time.get_ticks_usec()
	var shell := await _make_shell()
	shell.use_settings(UserSettings.new(path))
	var slider := shell.layers_panel().opacity_slider()
	var rect := slider.get_global_rect()
	var y := rect.get_center().y
	await _drag_at(Vector2(rect.position.x + rect.size.x * 0.99, y), Vector2(rect.position.x + rect.size.x * 0.5, y))
	assert_float(Session.layers().opacity("terrain")).is_equal_approx(0.5, 1e-6)
	assert_float(slider.value).is_equal_approx(50.0, 1e-6)
	assert_float(UserSettings.new(path).terrain_opacity()).is_equal_approx(0.5, 1e-6)

	var field := TerrainField.new()
	auto_free(field)
	Session.layers().set_visible("terrain", true)
	await _drag_at(Vector2(rect.position.x + rect.size.x * 0.5, y), Vector2(rect.position.x - 30.0, y))
	assert_float(Session.layers().opacity("terrain")).is_equal_approx(0.0, 1e-6)
	field._on_layers_changed()
	assert_bool(field.visible).append_failure_message("the terrain is drawn at 0 %").is_false()
	assert_float(UserSettings.new(path).terrain_opacity()).is_equal_approx(0.0, 1e-6)

	await _drag_at(Vector2(rect.position.x + rect.size.x * 0.001, y), Vector2(rect.end.x + 30.0, y))
	assert_float(Session.layers().opacity("terrain")).is_equal_approx(1.0, 1e-6)
	field._on_layers_changed()
	assert_bool(field.visible).is_true()
	shell.close_dialogs()
	DirAccess.remove_absolute(ProjectSettings.globalize_path(path))


## Presses at `from`, moves to `to` with the button held, and releases there, through Input.parse_input_event (headless only).
func _drag_at(from: Vector2, to: Vector2) -> void:
	Input.warp_mouse(from)
	await get_tree().process_frame
	await get_tree().process_frame
	var press := InputEventMouseButton.new()
	press.button_index = MOUSE_BUTTON_LEFT
	press.pressed = true
	press.position = from
	press.global_position = from
	Input.parse_input_event(press)
	await get_tree().process_frame
	Input.warp_mouse(to)
	var motion := InputEventMouseMotion.new()
	motion.position = to
	motion.global_position = to
	motion.button_mask = MOUSE_BUTTON_MASK_LEFT
	Input.parse_input_event(motion)
	await get_tree().process_frame
	var release := InputEventMouseButton.new()
	release.button_index = MOUSE_BUTTON_LEFT
	release.pressed = false
	release.position = to
	release.global_position = to
	Input.parse_input_event(release)
	await _settle()


## T-144 B review item 6: the readout is as wide as "100 %", and the row's gap is set, so the slider does not shift as the value changes.
func test_the_opacity_readout_is_as_wide_as_its_widest_text_and_the_row_has_gaps() -> void:
	Session.layers().set_opacity("terrain", 0.5)
	var panel: LayersPanel = await _make_panel()
	var readout := panel.find_child("TerrainOpacityValue", true, false) as Label
	assert_object(readout).is_not_null()
	assert_float(readout.custom_minimum_size.x).is_greater(0.0)
	assert_float(readout.get_combined_minimum_size().x).is_less_equal(readout.custom_minimum_size.x + 0.5)
	var row := panel.find_child("TerrainOpacityRow", true, false) as HBoxContainer
	assert_int(row.get_theme_constant("separation")).is_equal(LayersPanel.OPACITY_GAP_PX)
	assert_str(readout.text).is_equal("50 %")


## T-144 B review item 6: a wheel change, which leaves no drag to end, is written to the settings file 0.5 s after the last change.
func test_a_wheel_change_is_saved_half_a_second_after_the_last_change() -> void:
	var path := "user://t144b_wheel_%d.cfg" % Time.get_ticks_usec()
	var shell := await _make_shell()
	shell.use_settings(UserSettings.new(path))
	var slider := shell.layers_panel().opacity_slider()
	slider.value = 50.0
	var rect := slider.get_global_rect()
	var at := rect.get_center()
	Input.warp_mouse(at)
	await get_tree().process_frame
	var wheel := InputEventMouseButton.new()
	wheel.button_index = MOUSE_BUTTON_WHEEL_UP
	wheel.pressed = true
	wheel.position = at
	wheel.global_position = at
	Input.parse_input_event(wheel)
	var end := wheel.duplicate() as InputEventMouseButton
	end.pressed = false
	Input.parse_input_event(end)
	await _settle()
	assert_float(Session.layers().opacity("terrain")).is_equal_approx(slider.value / 100.0, 1e-6)
	assert_bool(slider.value > 50.0).is_true()
	await get_tree().create_timer(0.8).timeout
	assert_float(UserSettings.new(path).terrain_opacity()).is_equal_approx(slider.value / 100.0, 1e-6)
	shell.close_dialogs()
	DirAccess.remove_absolute(ProjectSettings.globalize_path(path))


# --- the context sources (T-150 C) -----------------------------------------------------------------------------------

func _seed_context_sources() -> void:
	_replies["source.list"] = _res({"sources": [
		_source("b-harbour", "buildings", "Harbour blocks", {"object_count": 3}),
		_source("w-river", "water", "Vltava", {"object_count": 1}),
	]})
	Session.fetch_sources()


func test_context_sources_sit_under_their_kind_with_their_feature_counts() -> void:
	_seed_context_sources()
	var panel := await _make_panel()
	var groups := _top_items(panel)
	# Track, Terrain and Imagery come first; the context groups follow, Buildings then Water (Vegetation has no source).
	assert_int(groups.size()).is_equal(5)
	assert_str(groups[3].get_text(0)).is_equal("Buildings")
	assert_str(groups[4].get_text(0)).is_equal("Water")
	assert_int(groups[3].get_children().size()).is_equal(1)
	assert_str(panel.row(LayersPanel.ROW_SOURCE, "b-harbour").get_text(0)).is_equal("Harbour blocks · 3 features")
	assert_str(panel.row(LayersPanel.ROW_SOURCE, "w-river").get_text(0)).is_equal("Vltava · 1 feature")


func test_a_context_group_has_no_row_without_a_source_of_its_kind() -> void:
	_seed_fixture()
	var panel := await _make_panel()
	assert_object(panel.row(LayersPanel.ROW_LAYER, "buildings")).is_null()
	assert_object(panel.row(LayersPanel.ROW_LAYER, "vegetation")).is_null()
	assert_object(panel.row(LayersPanel.ROW_LAYER, "water")).is_null()


func test_the_context_eyes_are_enabled_and_say_hide_while_shown() -> void:
	_seed_context_sources()
	var panel := await _make_panel()
	var harbour := panel.row(LayersPanel.ROW_SOURCE, "b-harbour")
	assert_bool(harbour.is_button_disabled(0, 0)).is_false()
	assert_str(_eye_tip(harbour)).is_equal("Hide")
	var group := _top_items(panel)[3]
	assert_bool(group.is_button_disabled(0, 0)).is_false()
	assert_str(_eye_tip(group)).is_equal("Hide")


func test_a_context_tooltip_gives_its_feature_count_in_the_singular_and_the_plural() -> void:
	_seed_context_sources()
	var panel := await _make_panel()
	assert_str(panel.row(LayersPanel.ROW_SOURCE, "b-harbour").get_tooltip_text(0)).is_equal("Harbour blocks\n3 features")
	assert_str(panel.row(LayersPanel.ROW_SOURCE, "w-river").get_tooltip_text(0)).is_equal("Vltava\n1 feature")


func test_a_context_eye_draws_the_plain_icon_on_both_presets() -> void:
	_seed_context_sources()
	var panel := await _make_panel()
	var host := panel.get_parent() as Control
	for theme_path in [_THEME, _SANDBOX_THEME]:
		host.theme = load(theme_path) as Theme
		await _settle()
		var texture := panel.row(LayersPanel.ROW_SOURCE, "b-harbour").get_button(0, 0)
		assert_object(texture).append_failure_message("%s: the enabled eye draws the plain icon" % theme_path).is_same(Ribbon.load_icon("eye_open"))


func test_a_missing_eye_icon_is_dimmed_to_no_icon() -> void:
	var panel := await _make_panel()
	assert_object(panel._dimmed_icon("no_such_eye_icon", Color.RED)).is_null()
	assert_object(panel._dimmed_icon("no_such_eye_icon", Color.RED)).is_null()


func test_the_context_eyes_share_the_plain_open_icon() -> void:
	_seed_context_sources()
	var panel := await _make_panel()
	var harbour := panel.row(LayersPanel.ROW_SOURCE, "b-harbour").get_button(0, 0)
	assert_object(harbour).is_same(Ribbon.load_icon("eye_open"))
	assert_object(panel.row(LayersPanel.ROW_SOURCE, "w-river").get_button(0, 0)).is_same(harbour)
	assert_object(_top_items(panel)[3].get_button(0, 0)).is_same(harbour)
	EventBus.source_list_changed.emit()
	await _settle()
	assert_object(panel.row(LayersPanel.ROW_SOURCE, "b-harbour").get_button(0, 0)).is_same(harbour)


func test_an_enabled_eye_keeps_the_plain_icon() -> void:
	_seed_fixture()
	var panel := await _make_panel()
	assert_object(panel.row(LayersPanel.ROW_SOURCE, "t-coarse").get_button(0, 0)).is_same(Ribbon.load_icon("eye_open"))


func test_a_press_on_a_context_group_eye_hides_and_shows_its_layer() -> void:
	_seed_context_sources()
	Session.layers().define("buildings", "Buildings")
	var panel := await _make_panel()
	await panel.press_eye(panel.row(LayersPanel.ROW_LAYER, "buildings"))
	assert_bool(Session.layers().is_visible("buildings")).append_failure_message("the press did not hide the context layer").is_false()
	await _settle()
	await panel.press_eye(panel.row(LayersPanel.ROW_LAYER, "buildings"))
	assert_bool(Session.layers().is_visible("buildings")).append_failure_message("the second press did not show it").is_true()


func test_a_press_on_a_context_eye_asks_for_the_flipped_flag() -> void:
	_seed_context_sources()
	_replies["source.update"] = Callable(self, "_echo_context_update")
	var panel := await _make_panel()
	await panel.press_eye(panel.row(LayersPanel.ROW_SOURCE, "b-harbour"))
	assert_bool(_requests.has("source.update")).is_true()
	assert_str(String(_params["source.update"]["source_id"])).is_equal("b-harbour")
	# The source was shown, so the eye asks to hide it: the flag sent is false, not the flag it had.
	assert_bool(_params["source.update"]["shown"]).is_false()
	assert_bool(_statuses.has("Could not change “Harbour blocks”. Try again.")).is_false()


func test_a_context_eye_waits_for_its_reply_and_sends_no_second_request() -> void:
	_seed_context_sources()
	_held_reply = _res(_source("b-harbour", "buildings", "Harbour blocks", {"object_count": 3, "shown": false}))
	_replies["source.update"] = Callable(self, "_held")
	var panel := await _make_panel()
	panel.press_eye(panel.row(LayersPanel.ROW_SOURCE, "b-harbour"))
	await _settle()
	var calls := _requests.count("source.update")
	assert_int(calls).is_equal(1)
	# While the reply is pending the eye is disabled and dimmed, as a blocked terrain eye is.
	assert_bool(panel.row(LayersPanel.ROW_SOURCE, "b-harbour").is_button_disabled(0, 0)).is_true()
	panel.press_eye(panel.row(LayersPanel.ROW_SOURCE, "b-harbour"))
	await _settle()
	assert_int(_requests.count("source.update")).is_equal(calls)
	_gate[0] = true
	await _settle()
	await _settle()
	assert_bool(panel.row(LayersPanel.ROW_SOURCE, "b-harbour").is_button_disabled(0, 0)).is_false()


## The `source.update` answer for a context source: the source as the backend would send it, with the flag asked for.
func _echo_context_update(params: Dictionary) -> IpcEnvelope:
	return _res(_source(String(params["source_id"]), "buildings", "Harbour blocks", {"object_count": 3, "shown": params["shown"]}))


func test_removing_a_context_source_asks_for_it_like_a_terrain_source() -> void:
	_seed_context_sources()
	var panel := await _make_panel()
	panel.remove_requested.connect(_record_removal)
	panel.open_context_menu(panel.row(LayersPanel.ROW_SOURCE, "w-river"), Vector2(20.0, 20.0))
	panel.context_menu().id_pressed.emit(0)
	panel.remove_requested.disconnect(_record_removal)
	assert_array(Array(_removed)).contains_exactly(["w-river"])
	panel.context_menu().hide()


# --- the round-3 keys of the Layers panel (T-162) ----------------------------------------------------------------------

## A camera that records the points it is flown to, and does not move (T-162, item 11).
class SpyCamera extends CameraManager:
	var flown: Array[PackedFloat64Array] = []

	func fly_to(point: PackedFloat64Array, _offset_px: Vector2 = Vector2.ZERO) -> void:
		flown.append(point)


## A baked table of `alignment_id` whose start is at (1, 2, 3), for the Enter that flies to an alignment (T-162, item 11).
func _table_of(alignment_id: String) -> AlignmentTable:
	var envelope := IpcEnvelope.new()
	envelope.result = {"alignment_id": alignment_id, "row_count": 3, "station_start": 0.0, "station_end": 20.0}
	envelope.blobs = {
		"station": PackedFloat32Array([0.0, 10.0, 20.0]),
		"position": PackedVector3Array([Vector3(1.0, 2.0, 3.0), Vector3(4.0, 5.0, 6.0), Vector3(7.0, 8.0, 9.0)]),
	}
	return AlignmentTable.from_envelope(envelope)


func _char_key(character: String, keycode: Key) -> void:
	var event := InputEventKey.new()
	event.keycode = keycode
	event.physical_keycode = keycode
	event.unicode = character.unicode_at(0)
	event.pressed = true
	get_viewport().push_input(event)


## T-162 (round 3, item 12): Left folds an open group, and a rebuild draws the group folded as it was left; Right unfolds it.
func test_left_folds_a_group_and_a_rebuild_keeps_it_folded() -> void:
	_seed_fixture()
	var panel := await _make_panel()
	panel.tree().grab_focus()
	await _settle()
	panel.tree().set_selected(panel.row(LayersPanel.ROW_LAYER, "track"), 0)
	await _settle()
	_tap(KEY_LEFT)
	await _settle()
	assert_bool(panel.row(LayersPanel.ROW_LAYER, "track").collapsed).append_failure_message("Left did not fold the group").is_true()
	EventBus.alignments_changed.emit()
	await _settle()
	await _settle()
	assert_bool(panel.row(LayersPanel.ROW_LAYER, "track").collapsed).append_failure_message("the rebuild unfolded the group").is_true()
	_tap(KEY_RIGHT)
	await _settle()
	assert_bool(panel.row(LayersPanel.ROW_LAYER, "track").collapsed).append_failure_message("Right did not unfold the group").is_false()


## T-162 (round 3, item 12): Left on a row under a group selects that group, as a tree does; the group selection clears the Session selection.
func test_left_on_a_child_row_selects_its_group() -> void:
	_seed_fixture()
	var panel := await _make_panel()
	panel.tree().grab_focus()
	await _settle()
	panel.tree().set_selected(panel.row(LayersPanel.ROW_ALIGNMENT, "al-1"), 0)
	await _settle()
	assert_bool(Session.selection().is_selected(SelectionState.KIND_ALIGNMENT, "al-1")).is_true()
	_tap(KEY_LEFT)
	await _settle()
	var chosen := panel.tree().get_selected()
	assert_object(chosen).append_failure_message("Left on a child row selected nothing").is_not_null()
	assert_str(String(chosen.get_metadata(0).get("id", ""))).is_equal("track")
	assert_str(String(Session.selection().kind())).is_empty()


## T-162 (round 3, item 11): Enter on an alignment row flies the camera to the alignment's start, from its baked table; Enter on a source row
## does nothing. A double-click on the alignment row flies too.
func test_enter_on_an_alignment_row_flies_to_its_start_and_a_source_row_does_not() -> void:
	var shell := await _make_shell()
	_seed_fixture()
	await _settle()
	var camera := SpyCamera.new()
	shell.world_root().add_child(camera)
	auto_free(camera)
	shell.bind_camera_manager(camera)
	var table := _table_of("al-1")
	Session.set(&"_alignment_tables", {"al-1": {"spacing_m": 1.0, "table": table}})
	shell.focus_regions().focus(&"layers")
	await _settle()
	var panel := shell.layers_panel()
	panel.tree().set_selected(panel.row(LayersPanel.ROW_ALIGNMENT, "al-1"), 0)
	await _settle()
	_tap(KEY_ENTER)
	await _settle()
	assert_int(camera.flown.size()).append_failure_message("Enter on an alignment row did not fly").is_equal(1)
	assert_bool(Origin.length64(Origin.diff64(camera.flown[0], table.position64_at(table.station_start()))) < 1e-6).append_failure_message("the point is not the alignment's start: %s" % str(camera.flown[0])).is_true()
	panel.tree().set_selected(panel.row(LayersPanel.ROW_SOURCE, "i-ortho"), 0)
	await _settle()
	_tap(KEY_ENTER)
	await _settle()
	assert_int(camera.flown.size()).append_failure_message("Enter on a source row flew the camera").is_equal(1)
	await _click_row(panel, panel.row(LayersPanel.ROW_ALIGNMENT, "al-1"))
	var at := panel.tree().get_global_rect().position + _row_local(panel, panel.row(LayersPanel.ROW_ALIGNMENT, "al-1"))
	var double := InputEventMouseButton.new()
	double.button_index = MOUSE_BUTTON_LEFT
	double.pressed = true
	double.double_click = true
	double.position = at
	double.global_position = at
	get_viewport().push_input(double)
	await _settle()
	assert_int(camera.flown.size()).append_failure_message("a double-click on the alignment row did not fly").is_equal(2)
	Session.set(&"_alignment_tables", {})


## T-162 (round 3, item 12): F6 into Layers highlights the first row when none is highlighted, and leaves the Session selection and the
## Inspector alone. A highlighted alignment stays the one the user selected.
func test_f6_into_layers_highlights_the_first_row_and_leaves_the_selection_alone() -> void:
	var shell := await _make_shell()
	_seed_fixture()
	await _settle()
	Session.selection().clear()
	await _settle()
	shell.focus_regions().focus(&"view")
	await _settle()
	_tap(KEY_F6)
	await _settle()
	assert_str(String(shell.focus_regions().current())).is_equal("layers")
	var first := shell.layers_panel().tree().get_selected()
	assert_object(first).append_failure_message("F6 highlighted no row").is_not_null()
	assert_str(String(first.get_metadata(0).get("id", ""))).is_equal("track")
	assert_str(String(Session.selection().kind())).append_failure_message("F6 changed the Session selection").is_empty()
	assert_str(String(shell.inspector_panel().subject())).is_equal("project")
	shell.focus_regions().focus(&"view")
	await _settle()
	Session.selection().select(SelectionState.KIND_ALIGNMENT, "al-2")
	await _settle()
	_tap(KEY_F6, true)
	await _settle()
	var kept := shell.layers_panel().tree().get_selected()
	assert_str(String(kept.get_metadata(0).get("id", ""))).append_failure_message("F6 moved the highlight off the selected row").is_equal("al-2")
	assert_bool(Session.selection().is_selected(SelectionState.KIND_ALIGNMENT, "al-2")).is_true()


## T-162 (round 3, item 12): a selection cleared by another control (the view's click, a removal) ends the key's choice of a row, so no stale
## highlight stays on it.
func test_a_selection_cleared_elsewhere_ends_the_key_choice() -> void:
	var shell := await _make_shell()
	_seed_fixture()
	await _settle()
	shell.focus_regions().focus(&"layers")
	await _settle()
	var panel := shell.layers_panel()
	panel.tree().set_selected(panel.row(LayersPanel.ROW_ALIGNMENT, "al-1"), 0)
	await _settle()
	assert_bool(Session.selection().is_selected(SelectionState.KIND_ALIGNMENT, "al-1")).is_true()
	Session.selection().clear()
	await _settle()
	await _settle()
	assert_object(panel.tree().get_selected()).append_failure_message("a row stayed highlighted after the selection was cleared").is_null()


## T-162 (round 3, item 9): Delete with the Layers panel focused and a source row selected asks before removing it.
func test_delete_from_layers_asks_before_removing_the_selected_source() -> void:
	var shell := await _make_shell()
	_seed_fixture()
	await _settle()
	shell.focus_regions().focus(&"layers")
	await _settle()
	Session.selection().select(SelectionState.KIND_SOURCE, "i-ortho")
	await _settle()
	_tap(KEY_DELETE)
	await _settle()
	assert_bool(shell.remove_source_dialog().visible).append_failure_message("Delete from Layers did not ask").is_true()
	assert_str(shell.remove_source_dialog().source_id()).is_equal("i-ortho")
	shell.close_dialogs()


## T-162 (round 3, item 9): Ctrl+Shift+D with the Layers panel focused opens the Data sources popover, as from the view.
func test_ctrl_shift_d_from_layers_opens_the_data_sources_popover() -> void:
	var shell := await _make_shell()
	Session.set_data_sources(_entries_for_the_sources_button())
	await _settle()
	shell.focus_regions().focus(&"layers")
	await _settle()
	_tap(KEY_D, true, true)
	await _settle()
	assert_bool(shell.data_sources_popover().visible).append_failure_message("Ctrl+Shift+D from Layers did not open the popover").is_true()
	shell.close_data_sources()
	Session.set_data_sources([] as Array[Dictionary])


## T-162 (round 3, item 9): Delete does not act from the Inspector, which is not a source key's region.
func test_delete_from_the_inspector_does_nothing() -> void:
	var shell := await _make_shell()
	_seed_fixture()
	await _settle()
	Session.selection().select(SelectionState.KIND_SOURCE, "i-ortho")
	await _settle()
	shell.focus_regions().focus(&"inspector")
	await _settle()
	_tap(KEY_DELETE)
	await _settle()
	assert_bool(shell.remove_source_dialog().visible).is_false()


## T-162 (round 3, item 12): the type-ahead of the Tree takes a letter with Layers focused, and B, a view key, does nothing there.
func test_type_ahead_takes_the_letter_and_b_is_a_view_key() -> void:
	var shell := await _make_shell()
	_seed_fixture()
	await _settle()
	var before := shell.source_boundaries()
	shell.focus_regions().focus(&"layers")
	await _settle()
	_char_key("i", KEY_I)
	await _settle()
	var chosen := shell.layers_panel().tree().get_selected()
	assert_object(chosen).append_failure_message("the type-ahead of Layers selected no row").is_not_null()
	assert_str(String(chosen.get_metadata(0).get("id", ""))).append_failure_message("the letter i did not reach the tree").is_equal("imagery")
	_char_key("b", KEY_B)
	await _settle()
	assert_bool(shell.source_boundaries()).append_failure_message("B acted with Layers focused").is_equal(before)
	shell.focus_regions().focus(&"view")
	await _settle()
	_char_key("b", KEY_B)
	await _settle()
	assert_bool(shell.source_boundaries()).append_failure_message("B did not act with the view focused").is_not_equal(before)
	shell.set_source_boundaries(before)


## T-162 (round 3, item 7): the Tree's own focus box and its focused selection border are in both presets' themes, and so are the focus
## boxes of the slider and the tab bar.
func test_the_focus_boxes_of_the_tree_the_slider_and_the_tab_bar_are_in_both_presets() -> void:
	for path: String in [_THEME, _SANDBOX_THEME]:
		var theme := load(path) as Theme
		var focus := theme.get_stylebox(&"focus", &"Tree") as StyleBoxFlat
		assert_object(focus).append_failure_message("%s: Tree focus" % path).is_not_null()
		assert_int(focus.border_width_left).is_equal(2)
		assert_bool(focus.draw_center).is_false()
		var selected := theme.get_stylebox(&"selected_focus", &"Tree") as StyleBoxFlat
		assert_object(selected).append_failure_message("%s: Tree selected_focus" % path).is_not_null()
		assert_int(selected.border_width_left).is_equal(2)
		assert_bool(selected.border_color.is_equal_approx(focus.border_color)).append_failure_message("%s: the selected focus border is not the accent" % path).is_true()
		assert_object(theme.get_stylebox(&"focus", &"HSlider")).append_failure_message("%s: slider focus" % path).is_not_null()
		assert_object(theme.get_stylebox(&"tab_focus", &"TabBar")).append_failure_message("%s: tab bar focus" % path).is_not_null()


func test_a_layer_heading_is_translated_by_its_id_and_an_unknown_id_keeps_its_name() -> void:
	assert_str(LayersPanel.layer_title("track", "Track")).is_equal("Tracks")
	assert_str(LayersPanel.layer_title("terrain", "anything")).is_equal("Terrain")
	assert_str(LayersPanel.layer_title("road-kind", "Road")).is_equal("Road")
	TranslationServer.set_pseudolocalization_enabled(true)
	var shown := LayersPanel.layer_title("water", "Water")
	TranslationServer.set_pseudolocalization_enabled(false)
	assert_bool(shown.begins_with("[")).is_true()


# --- T-349: the structures, the findings, the quiet eyes and the folding ----------------------------------------

func test_structures_are_rows_and_their_eye_hides_them() -> void:
	_seed_fixture()
	Session.layers().define("structures", "Structures")
	Session.layers().define("objects.structure_part", "Structure part")
	var panel := await _make_panel()
	assert_object(panel.row(LayersPanel.ROW_LAYER, LayersPanel.STRUCTURES_GROUP)).is_null()
	panel.set_place_rows([{"id": "p-1", "select": SelectionState.KIND_OBJECT, "layer": "objects.structure_part", "text": "Platform 1", "tooltip": "Platform 1\nkm 1.000"},
		{"id": "s-1", "select": SelectionState.KIND_STRUCTURE, "layer": "structures", "text": "Bridge, km 2.000", "tooltip": ""}] as Array[Dictionary])
	await _settle()
	panel.select_row(panel.row(LayersPanel.ROW_PLACE, "s-1"))
	assert_that(Session.selection().kind()).is_equal(SelectionState.KIND_STRUCTURE)
	assert_str(Session.selection().id()).is_equal("s-1")
	Session.selection().select(SelectionState.KIND_OBJECT, "p-1")
	await _settle()
	assert_object(panel.tree().get_selected()).is_same(panel.row(LayersPanel.ROW_PLACE, "p-1"))
	panel.press_eye(panel.row(LayersPanel.ROW_LAYER, LayersPanel.STRUCTURES_GROUP))
	assert_bool(Session.layers().is_visible("structures")).is_false()
	assert_bool(Session.layers().is_visible("objects.structure_part")).is_false()
	await _settle()
	assert_str(_eye_tip(panel.row(LayersPanel.ROW_LAYER, LayersPanel.STRUCTURES_GROUP))).is_equal("Show")
	# Hidden elsewhere, one of the two is enough for the eye to offer to show them, and with them the Objects group.
	Session.layers().set_visible("structures", true)
	Session.layers().define("objects", "Objects", false)
	await _settle()
	panel.press_eye(panel.row(LayersPanel.ROW_LAYER, LayersPanel.STRUCTURES_GROUP))
	for layer_id: String in ["structures", "objects", "objects.structure_part"]:
		assert_bool(Session.layers().is_visible(layer_id)).append_failure_message(layer_id).is_true()
	Session.layers().undefine("objects")
	Session.selection().clear()
	Session.layers().undefine("structures")
	Session.layers().undefine("objects.structure_part")


func test_a_row_with_findings_has_a_sign_that_asks_for_them() -> void:
	_seed_fixture()
	var panel := await _make_panel()
	var id := String(Session.alignments()[0]["alignment_id"])
	var item := panel.row(LayersPanel.ROW_ALIGNMENT, id)
	assert_int(item.get_button_by_id(0, LayersPanel.FINDINGS_BUTTON_ID)).is_equal(-1)
	panel.set_findings({id: "Too little cant"})
	await _settle()
	item = panel.row(LayersPanel.ROW_ALIGNMENT, id)
	var index := item.get_button_by_id(0, LayersPanel.FINDINGS_BUTTON_ID)
	assert_str(item.get_button_tooltip_text(0, index)).is_equal("Too little cant")
	assert_that(item.get_button_color(0, index)).is_equal(_theme_colour("warning"))
	var asked := []
	panel.findings_requested.connect(func(object_id: String) -> void: asked.append(object_id))
	panel.tree().button_clicked.emit(item, 0, LayersPanel.FINDINGS_BUTTON_ID, MOUSE_BUTTON_LEFT)
	assert_array(asked).is_equal([id])
	Session.selection().select(SelectionState.KIND_ALIGNMENT, id)
	await _settle()
	var enter := InputEventKey.new()
	enter.keycode = KEY_ENTER
	enter.shift_pressed = true
	enter.pressed = true
	panel.tree().gui_input.emit(enter)
	assert_array(asked).is_equal([id, id])
	Session.selection().clear()


## T-349: the shell takes the findings of the checks to the rows, and a sign opens the list, not the report, with the object in its filter.
func test_the_shell_shows_the_issues_of_a_signed_row() -> void:
	var shell: UiShell = await _make_shell()
	var found := ChecksFakes.issue("w", "design-9", 5.0, 6.0, "warning")
	found["objects"] = ["platform-1", "design-9"]
	shell.checks().apply_issues({"issues": [found], "not_checked": [], "revision": 3, "stale": false, "packs": []})
	assert_bool((shell.layers_panel()._findings as Dictionary).has("platform-1")).is_true()
	shell._check_report.show_report(true)
	shell.layers_panel().findings_requested.emit("platform-1")
	assert_bool(shell.is_issue_list_open()).is_true()
	assert_bool(shell._check_report.visible).is_false()
	assert_str(String(shell.issue_list().filters()["object"])).is_equal("platform-1")
	assert_int(shell.issue_list().filter_controls()[3].selected).is_greater(0)
	EventBus.project_changed.emit()
	assert_str(String(shell.issue_list().filters()["object"])).is_empty()
	shell.show_issue_list(false)


func test_the_eye_of_a_shown_row_is_drawn_under_the_pointer_and_on_the_selected_row() -> void:
	_seed_fixture()
	var panel := await _make_panel()
	var coarse := panel.row(LayersPanel.ROW_SOURCE, "t-coarse")
	assert_float(coarse.get_button_color(0, 0).a).is_equal(0.0)
	assert_float(panel.row(LayersPanel.ROW_SOURCE, "i-hidden").get_button_color(0, 0).a).is_equal(1.0)
	panel._hover(coarse)
	assert_float(coarse.get_button_color(0, 0).a).is_equal(1.0)
	panel._hover(null)
	assert_float(coarse.get_button_color(0, 0).a).is_equal(0.0)
	Session.selection().select(SelectionState.KIND_SOURCE, "t-coarse")
	await _settle()
	assert_float(panel.row(LayersPanel.ROW_SOURCE, "t-coarse").get_button_color(0, 0).a).is_equal(1.0)
	Session.selection().clear()


func test_a_low_panel_folds_the_terrain_until_it_is_unfolded_or_selected_in() -> void:
	_seed_fixture()
	var panel := await _make_panel()
	panel.fold_below_px = LayersPanel.FOLD_BELOW_PX
	panel._queue_rebuild()
	await _settle()
	assert_bool(panel.row(LayersPanel.ROW_LAYER, "track").collapsed).is_false()
	assert_bool(panel.row(LayersPanel.ROW_LAYER, "terrain").collapsed).is_true()
	Session.selection().select(SelectionState.KIND_SOURCE, "t-coarse")
	await _settle()
	assert_bool(panel.row(LayersPanel.ROW_LAYER, "terrain").collapsed).is_false()
	Session.selection().clear()
	await _settle()
	var terrain := panel.row(LayersPanel.ROW_LAYER, "terrain")
	assert_bool(terrain.collapsed).is_true()
	var tip := func() -> String:
		var row := panel.row(LayersPanel.ROW_LAYER, "terrain")
		return row.get_button_tooltip_text(0, row.get_button_by_id(0, LayersPanel.FOLD_BUTTON_ID))
	assert_str(tip.call()).is_equal("Unfold")
	panel.tree().button_clicked.emit(terrain, 0, LayersPanel.FOLD_BUTTON_ID, MOUSE_BUTTON_LEFT)
	await _settle()
	assert_str(tip.call()).is_equal("Fold")
	assert_bool(panel.row(LayersPanel.ROW_LAYER, "terrain").collapsed).is_false()


## One unavailable source puts its word into the second column; the other rows keep their whole width, and their eye at its right end works.
func test_an_unavailable_source_does_not_cut_the_other_names_short() -> void:
	_seed_fixture()
	var panel := await _make_panel()
	assert_bool(panel.row(LayersPanel.ROW_SOURCE, "t-cutting").get_expand_right(0)).is_false()
	var item := panel.row(LayersPanel.ROW_SOURCE, "t-coarse")
	assert_bool(item.get_expand_right(0)).is_true()
	assert_float(_eye_local(panel, item).x).is_greater(panel.tree().get_item_area_rect(item, 0).end.x)

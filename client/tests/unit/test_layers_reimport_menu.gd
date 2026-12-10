extends GdUnitTestSuite
## The Layers panel's context menu for a source (T-156 B1): "Re-import…" for a file source of a terrain or a context kind (never for
## imagery or an online source), "Changes…" enabled only while a change report exists, "Hidden objects…" for a context source with hidden
## objects, and the signals each item emits. The backend answers through the source seam, so the menu state is read as the panel reads it.

const _FILE_OBJECT := {"type": "file", "paths": ["b.geojson"], "sha256": ["0"]}
const _PROVIDER_OBJECT := {"type": "provider", "provider_id": "osm-overpass", "query": "{}", "sha256": []}
const _CHANGES := {
	"added": [], "changed": [], "removed": [], "added_count": 1, "changed_count": 0, "removed_count": 0,
	"unchanged_count": 4, "orphaned_count": 0, "orphaned_overrides": [], "truncated": false,
}

var _replies: Dictionary = {}
var _origins: Dictionary = {}
var _changes_by_source: Dictionary = {}
var _requested: PackedStringArray = PackedStringArray()
var _reimports: PackedStringArray = PackedStringArray()
var _changes_asked: PackedStringArray = PackedStringArray()
var _changes_chosen: PackedStringArray = PackedStringArray()
var _hidden_chosen: PackedStringArray = PackedStringArray()
## The overrides `context.overrides` lists in this test; none by default, so the menu's Hidden objects… starts disabled.
var _overrides_listed: Array = []


func before_test() -> void:
	_replies = {}
	_origins = {}
	_changes_by_source = {}
	_requested = PackedStringArray()
	_reimports = PackedStringArray()
	_changes_asked = PackedStringArray()
	_changes_chosen = PackedStringArray()
	_hidden_chosen = PackedStringArray()
	_overrides_listed = []
	Session.set_source_request_override(_seam)
	Session.set_context_request_override(_context_seam)
	Session.fetch_overrides()
	Session.layers().define("track", "Track")
	Session.layers().define("terrain", "Terrain")
	Session.layers().define("imagery", "Imagery")


func after_test() -> void:
	Session.set_source_request_override(Callable())
	Session.set_context_request_override(Callable())
	Session.set_data_sources([] as Array[Dictionary])
	Session.selection().clear()


func _seam(method: String, params: Dictionary) -> Variant:
	_requested.append(method)
	if method == "source.get":
		return _res({"id": params["source_id"], "kind": "buildings", "name": "", "format_id": "geojson", "origin": _origins.get(params["source_id"], _FILE_OBJECT), "settings": {}})
	if method == "source.changes":
		_changes_asked.append(String(params["source_id"]))
		return _res({"changes": _changes_by_source.get(params["source_id"])})
	var reply: Variant = _replies.get(method)
	if reply is Callable:
		return await (reply as Callable).call(params)
	return reply


func _context_seam(method: String, _params: Dictionary) -> Variant:
	if method == "context.overrides":
		return _res({"overrides": _overrides_listed})
	return _res({})


func _res(result: Dictionary) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.result = result
	envelope.blobs = {}
	return envelope


func _source(id: String, kind: String, name: String, extra: Dictionary = {}) -> Dictionary:
	var entry := {"id": id, "kind": kind, "name": name, "format_id": "geojson", "object_count": 1, "imported_at": "2026-12-01",
		"attribution": "", "licence": "", "surface_model": false, "available": true, "shown": true, "resolution_m": null, "read_only": []}
	entry.merge(extra, true)
	return entry


func _seed(sources: Array) -> void:
	_replies["source.list"] = _res({"sources": sources})
	Session.fetch_sources()


func _panel() -> LayersPanel:
	var panel := LayersPanel.new()
	add_child(panel)
	auto_free(panel)
	return panel


func _settle() -> void:
	await get_tree().process_frame
	await get_tree().process_frame


func _item_texts(menu: PopupMenu) -> PackedStringArray:
	var texts := PackedStringArray()
	for index in menu.item_count:
		texts.append(menu.get_item_text(index))
	return texts


func _index_of(menu: PopupMenu, text: String) -> int:
	for index in menu.item_count:
		if menu.get_item_text(index) == text:
			return index
	return -1


func test_a_file_building_source_offers_reimport_changes_and_no_hidden_objects_without_a_report() -> void:
	_seed([_source("b-harbour", "buildings", "Harbour blocks", {"object_count": 3})])
	await _settle()
	var panel := _panel()
	await _settle()
	panel.open_context_menu(panel.row(LayersPanel.ROW_SOURCE, "b-harbour"), Vector2(20.0, 20.0))
	await _settle()
	var menu := panel.context_menu()
	assert_array(Array(_item_texts(menu))).contains_exactly(["Remove from project…", "Re-import…", "Changes…", "Hidden objects…"])
	assert_bool(menu.is_item_disabled(_index_of(menu, "Changes…"))).is_true()
	assert_bool(menu.is_item_disabled(_index_of(menu, "Hidden objects…"))).is_true()
	menu.hide()


func test_changes_is_enabled_while_a_report_exists() -> void:
	_changes_by_source["b-harbour"] = _CHANGES
	_seed([_source("b-harbour", "buildings", "Harbour blocks", {"object_count": 3})])
	await _settle()
	var panel := _panel()
	await _settle()
	panel.open_context_menu(panel.row(LayersPanel.ROW_SOURCE, "b-harbour"), Vector2(20.0, 20.0))
	await _settle()
	var menu := panel.context_menu()
	assert_bool(menu.is_item_disabled(_index_of(menu, "Changes…"))).is_false()
	menu.hide()


## T-156 B2: an online source is fetched again after its confirmation, so it offers Re-import; imagery is still never re-imported.
func test_an_online_source_offers_reimport_and_imagery_does_not() -> void:
	_origins["b-osm"] = _PROVIDER_OBJECT
	_seed([
		_source("b-osm", "buildings", "OpenStreetMap", {"object_count": 2}),
		_source("i-ortho", "imagery", "Ortho"),
	])
	await _settle()
	var panel := _panel()
	await _settle()
	panel.open_context_menu(panel.row(LayersPanel.ROW_SOURCE, "b-osm"), Vector2(20.0, 20.0))
	await _settle()
	assert_bool(_item_texts(panel.context_menu()).has("Re-import…")).is_true()
	panel.context_menu().hide()
	panel.open_context_menu(panel.row(LayersPanel.ROW_SOURCE, "i-ortho"), Vector2(20.0, 20.0))
	await _settle()
	assert_bool(_item_texts(panel.context_menu()).has("Re-import…")).is_false()
	panel.context_menu().hide()


## T-156 B2 (F60): an unavailable online source is still fetched again, so its Re-import… is enabled.
func test_an_unavailable_online_source_keeps_reimport_enabled() -> void:
	_origins["b-osm"] = _PROVIDER_OBJECT
	_seed([_source("b-osm", "buildings", "OpenStreetMap", {"available": false, "unavailable_reason": "The server could not be reached."})])
	await _settle()
	var panel := _panel()
	await _settle()
	panel.open_context_menu(panel.row(LayersPanel.ROW_SOURCE, "b-osm"), Vector2(20.0, 20.0))
	await _settle()
	var menu := panel.context_menu()
	var index := menu.get_item_index(LayersPanel.REIMPORT_ID)
	assert_int(index).is_greater_equal(0)
	assert_bool(menu.is_item_disabled(index)).is_false()
	menu.hide()


func test_a_file_terrain_source_offers_reimport_but_no_hidden_objects() -> void:
	_seed([_source("t-coarse", "terrain", "Coarse terrain", {"resolution_m": 5.0})])
	await _settle()
	var panel := _panel()
	await _settle()
	panel.open_context_menu(panel.row(LayersPanel.ROW_SOURCE, "t-coarse"), Vector2(20.0, 20.0))
	await _settle()
	assert_bool(_item_texts(panel.context_menu()).has("Re-import…")).is_true()
	assert_bool(_item_texts(panel.context_menu()).has("Hidden objects…")).is_false()
	panel.context_menu().hide()


func test_hidden_objects_is_enabled_while_the_source_hides_one() -> void:
	_seed([_source("b-harbour", "buildings", "Harbour blocks", {"object_count": 3})])
	_overrides_listed = [{"object_id": "g-1", "source_id": "b-harbour", "hidden": true, "height_m": null, "note": ""}]
	Session.fetch_overrides("b-harbour")
	await _settle()
	var panel := _panel()
	await _settle()
	panel.open_context_menu(panel.row(LayersPanel.ROW_SOURCE, "b-harbour"), Vector2(20.0, 20.0))
	await _settle()
	var menu := panel.context_menu()
	assert_bool(menu.is_item_disabled(_index_of(menu, "Hidden objects…"))).is_false()
	menu.hide()


func test_each_item_emits_its_own_signal_with_the_source_id() -> void:
	_changes_by_source["b-harbour"] = _CHANGES
	_seed([_source("b-harbour", "buildings", "Harbour blocks", {"object_count": 3})])
	await _settle()
	var panel := _panel()
	await _settle()
	panel.reimport_requested.connect(_record_reimport)
	panel.changes_requested.connect(_record_changes)
	panel.hidden_objects_requested.connect(_record_hidden)
	panel.open_context_menu(panel.row(LayersPanel.ROW_SOURCE, "b-harbour"), Vector2(20.0, 20.0))
	await _settle()
	var menu := panel.context_menu()
	menu.id_pressed.emit(menu.get_item_id(_index_of(menu, "Re-import…")))
	menu.id_pressed.emit(menu.get_item_id(_index_of(menu, "Changes…")))
	menu.id_pressed.emit(menu.get_item_id(_index_of(menu, "Hidden objects…")))
	panel.reimport_requested.disconnect(_record_reimport)
	panel.changes_requested.disconnect(_record_changes)
	panel.hidden_objects_requested.disconnect(_record_hidden)
	assert_array(Array(_reimports)).contains_exactly(["b-harbour"])
	assert_array(Array(_changes_chosen)).contains_exactly(["b-harbour"])
	assert_array(Array(_hidden_chosen)).contains_exactly(["b-harbour"])
	menu.hide()


func _record_reimport(source_id: String) -> void:
	_reimports.append(source_id)


func _record_changes(source_id: String) -> void:
	_changes_chosen.append(source_id)


func _record_hidden(source_id: String) -> void:
	_hidden_chosen.append(source_id)

extends GdUnitTestSuite
## The Inspector's source card (T-156 B2): an unavailable source gives its reason in full, and a provider snapshot gives its date with the
## time as the tooltip. A time the client cannot read gives no date row.

const _THEME := "res://addons/coypu_shell/ui/theme/engineering_theme.tres"
const _REASON := "Its coordinate system is not known, so it cannot be placed. Import it again with the CRS set."


func after_test() -> void:
	Session.set_source_request_override(Callable())
	EventBus.source_list_changed.emit()
	Session.set_data_sources([] as Array[Dictionary])
	Session.selection().clear()
	get_window().size = Vector2i(64, 64)


func _seam(method: String, _params: Dictionary, entry: Dictionary) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.result = {"sources": [entry]} if method == "source.list" else {}
	envelope.blobs = {}
	return envelope


func _source(id: String, extra: Dictionary) -> Dictionary:
	var entry := {"id": id, "kind": "buildings", "name": "Harbour blocks", "format_id": "geojson", "object_count": 3,
		"imported_at": "2026-12-03T10:15:00+00:00", "attribution": "", "licence": "", "surface_model": false,
		"available": true, "shown": true, "resolution_m": null, "read_only": []}
	entry.merge(extra, true)
	return entry


func _panel() -> InspectorPanel:
	get_window().size = Vector2i(320, 900)
	var host := Control.new()
	host.theme = load(_THEME) as Theme
	host.set_anchors_preset(Control.PRESET_TOP_LEFT)
	host.size = Vector2(320.0, 900.0)
	add_child(host)
	auto_free(host)
	var panel := InspectorPanel.new()
	host.add_child(panel)
	panel.position = Vector2.ZERO
	panel.size = Vector2(320.0, 900.0)
	await get_tree().process_frame
	await get_tree().process_frame
	return panel


## The sources come from `source.list` through the seam: a project replace asks the backend for them again, and must get this list.
## The panel is made first and the source selected after, as the Inspector's own tests do: the card is built for the selection it is shown.
func _show(entry: Dictionary) -> InspectorPanel:
	Session.set_source_request_override(_seam.bind(entry))
	Session.replace_project({"project_id": "p-b2", "crs": "EPSG:5514", "name": "B2", "base_point": {"easting": 1.0, "northing": 2.0,
		"height": 3.0}, "path": null, "dirty": false, "alignments": []}, PackedStringArray())
	await Session.fetch_sources()
	var panel := await _panel()
	Session.selection().select(SelectionState.KIND_SOURCE, String(entry["id"]))
	await get_tree().process_frame
	await get_tree().process_frame
	return panel


func test_an_unavailable_source_shows_its_reason_in_full() -> void:
	var panel := await _show(_source("b-harbour", {"available": false, "unavailable_reason": _REASON}))
	assert_str((panel.field(&"reason") as Label).text).is_equal(_REASON)


func test_an_available_source_has_no_reason_row() -> void:
	var panel := await _show(_source("b-harbour", {}))
	assert_object(panel.field(&"reason")).is_null()


func test_a_provider_snapshot_shows_its_date_and_its_time_as_the_tooltip() -> void:
	var panel := await _show(_source("b-osm", {"name": "OpenStreetMap", "provider_id": "osm-overpass", "provider_name": "OpenStreetMap",
		"fetched_at": "2026-12-06T14:03:22Z"}))
	var row := panel.field(&"snapshot") as Label
	assert_str(row.text).is_equal("OpenStreetMap data of 2026-12-06")
	assert_str(row.tooltip_text).is_equal("fetched at 14:03 UTC")


func test_a_snapshot_whose_time_cannot_be_read_gives_no_date_row() -> void:
	var panel := await _show(_source("b-osm", {"name": "OpenStreetMap", "provider_id": "osm-overpass", "provider_name": "OpenStreetMap",
		"fetched_at": "2026-02-30T14:03:22Z"}))
	assert_object(panel.field(&"snapshot")).is_null()

extends GdUnitTestSuite
## Session's snapshot dates, the provider each snapshot takes from its origin, the project warnings `project.get` gives again, and the
## providers `import.formats` lists (T-156 B2). The backend answers through the source seam, so no network is touched.

var _replies: Dictionary = {}
var _details: Dictionary = {}
var _requested: PackedStringArray = PackedStringArray()


func before_test() -> void:
	_replies = {}
	_details = {}
	_requested = PackedStringArray()
	# The catalogue titles are read once per session: a test starts with none, so each names its providers itself (fix round 1, N2).
	Session.set("_provider_titles", {})
	EventBus.source_list_changed.emit()
	Session.set_source_request_override(_seam)


func after_test() -> void:
	Session.set_source_request_override(Callable())
	EventBus.source_list_changed.emit()
	Session.set_data_sources([] as Array[Dictionary])


func _seam(method: String, params: Dictionary) -> Variant:
	_requested.append(method)
	if method == "source.get":
		return _res(_details.get(String(params["source_id"]), {}))
	var reply: Variant = _replies.get(method)
	if reply is Callable:
		return await (reply as Callable).call(params)
	return reply


func _res(result: Dictionary) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.result = result
	envelope.blobs = {}
	return envelope


func _snapshot(fetched_at: Variant, provider_id: String = "osm-overpass", provider_name: String = "") -> Dictionary:
	var source := {"id": "b-osm", "kind": "buildings", "name": "OpenStreetMap", "provider_id": provider_id, "fetched_at": fetched_at}
	if not provider_name.is_empty():
		source["provider_name"] = provider_name
	return source


func test_the_snapshot_line_names_the_provider_and_the_utc_date_and_its_tooltip_the_time() -> void:
	var source := _snapshot("2026-12-06T14:03:22Z", "osm-overpass", "OpenStreetMap")
	assert_str(Session.snapshot_date_text(source)).is_equal("OpenStreetMap data of 2026-12-06")
	assert_str(Session.snapshot_time_text(source)).is_equal("fetched at 14:03 UTC")
	# Without a name from the catalogue, a provider is named by its id (fix round 1, N2).
	assert_str(Session.snapshot_date_text(_snapshot("2026-12-06T14:03:22Z", "cuzk-zabaged"))).is_equal("cuzk-zabaged data of 2026-12-06")
	assert_str(Session.snapshot_date_text(_snapshot("2026-12-06T14:03:22Z", "cuzk-zabaged", "ZABAGED"))).is_equal("ZABAGED data of 2026-12-06")
	assert_str(Session.snapshot_date_text(_snapshot("2026-12-06T14:03:22Z", "unknown-provider"))).is_equal("unknown-provider data of 2026-12-06")


func test_fractional_seconds_and_a_zero_offset_are_read_as_utc() -> void:
	var source := _snapshot("2026-12-06T14:03:22.250+00:00", "osm-overpass", "OpenStreetMap")
	assert_str(Session.snapshot_date_text(source)).is_equal("OpenStreetMap data of 2026-12-06")
	assert_str(Session.snapshot_time_text(source)).is_equal("fetched at 14:03 UTC")


## A time the client cannot read as UTC shows nothing, rather than a wrong date: the time is untrusted input from the backend.
func test_an_unreadable_fetched_at_shows_no_date_and_no_time() -> void:
	for bad: Variant in ["", "yesterday", "2026-02-30T10:00:00Z", "2026-12-06 14:03:22Z", "2026-12-06T14:03:22+02:00", null, 1234]:
		var source := _snapshot(bad)
		assert_str(Session.snapshot_date_text(source)).append_failure_message("date for %s" % str(bad)).is_empty()
		assert_str(Session.snapshot_time_text(source)).append_failure_message("time for %s" % str(bad)).is_empty()


func test_a_snapshot_without_a_provider_shows_nothing() -> void:
	var source := {"id": "b-osm", "fetched_at": "2026-12-06T14:03:22Z"}
	assert_str(Session.snapshot_date_text(source)).is_empty()
	assert_bool(Session.is_snapshot_summary(source)).is_true()
	assert_bool(Session.is_snapshot_summary({"id": "t-file", "fetched_at": null})).is_false()


func test_a_snapshot_takes_its_provider_id_from_its_origin_and_a_file_source_takes_none() -> void:
	_replies["source.list"] = _res({"sources": [
		{"id": "b-osm", "kind": "buildings", "name": "OpenStreetMap", "fetched_at": "2026-12-06T14:03:22Z"},
		{"id": "t-file", "kind": "terrain", "name": "Survey", "fetched_at": null},
	]})
	_details["b-osm"] = {"id": "b-osm", "origin": {"type": "provider", "provider_id": "osm-overpass", "query": "{}", "sha256": []}}
	_details["t-file"] = {"id": "t-file", "origin": {"type": "file", "paths": ["a.xml"], "sha256": ["0"]}}
	_replies["import.formats"] = _res({"readers": [], "providers": [{"provider_id": "osm-overpass", "title": "OpenStreetMap", "server": ""}]})
	await Session.fetch_sources()
	var sources := Session.sources()
	assert_str(String(sources[0]["provider_id"])).is_equal("osm-overpass")
	assert_bool(sources[1].has("provider_id")).is_false()
	assert_str(Session.snapshot_date_text(sources[0])).is_equal("OpenStreetMap data of 2026-12-06")


func test_refresh_project_warnings_replaces_the_warnings_with_the_ones_project_get_gives() -> void:
	_replies["project.get"] = _res({"warnings": ["Source 'Harbour' is unavailable: its files are not in this project file."]})
	await Session.refresh_project_warnings()
	assert_array(Array(Session.project_warnings())).contains_exactly(
		["Source 'Harbour' is unavailable: its files are not in this project file."])
	_replies["project.get"] = _res({"warnings": []})
	await Session.refresh_project_warnings()
	assert_bool(Session.project_warnings().is_empty()).is_true()
	assert_bool(_requested.has("project.get")).is_true()


func test_fetch_provider_catalogue_gives_each_providers_server_and_osm_none() -> void:
	_replies["import.formats"] = _res({"readers": [], "providers": [
		{"provider_id": "osm-overpass", "title": "OpenStreetMap", "server": ""},
		{"provider_id": "cuzk-zabaged", "title": "ZABAGED", "server": "https://provider.test"},
	]})
	var catalogue := await Session.fetch_provider_catalogue()
	assert_int(catalogue.size()).is_equal(2)
	assert_str(String(catalogue[0]["server"])).is_empty()
	assert_str(String(catalogue[1]["server"])).is_equal("https://provider.test")


## The warnings are read again through their own signal, and the sources are not listed again (fix round 1, N3): the terrain and the
## context fields relist on a source-list change, which a warnings refresh must not cause.
func test_refreshing_the_warnings_announces_no_source_list_change() -> void:
	_replies["project.get"] = _res({"warnings": []})
	var announced: Array = []
	var listed := func() -> void: announced.append(true)
	var warned: Array = []
	var warned_listener := func() -> void: warned.append(true)
	EventBus.source_list_changed.connect(listed)
	EventBus.project_warnings_changed.connect(warned_listener)
	await Session.refresh_project_warnings()
	EventBus.source_list_changed.disconnect(listed)
	EventBus.project_warnings_changed.disconnect(warned_listener)
	assert_array(announced).is_empty()
	assert_array(warned).has_size(1)
	assert_bool(_requested.has("source.list")).is_false()

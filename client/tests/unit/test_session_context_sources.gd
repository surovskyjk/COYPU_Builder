extends GdUnitTestSuite
## Session's context data sources (T-155 Part C): the merge with the terrain's in `data_sources()`, the terrain entry that wins a shared
## source id, the copy and the emit rule of `set_context_data_sources`, and the clearing with the project caches. No backend.

var _emitted := 0


func before_test() -> void:
	_emitted = 0
	EventBus.data_sources_changed.connect(_on_changed)


func after_test() -> void:
	EventBus.data_sources_changed.disconnect(_on_changed)
	Session.set_data_sources([] as Array[Dictionary])
	Session.set_context_data_sources([] as Array[Dictionary])


func _on_changed() -> void:
	_emitted += 1


static func _entry(id: String, kind: String, attribution: String = "") -> Dictionary:
	return {"source_id": id, "kind": kind, "name": "Source " + id, "attribution": attribution, "notices": PackedStringArray()}


func test_the_context_entries_follow_the_terrain_ones_and_are_sorted_by_source_id() -> void:
	Session.set_data_sources([_entry("m-terrain", "terrain")] as Array[Dictionary])
	Session.set_context_data_sources([_entry("c-water", "water"), _entry("a-osm", "buildings")] as Array[Dictionary])
	var ids: Array = []
	for entry: Dictionary in Session.data_sources():
		ids.append(String(entry["source_id"]))
	assert_array(ids).is_equal(["m-terrain", "a-osm", "c-water"])


func test_the_context_entries_come_between_the_terrain_and_the_imagery_ones() -> void:
	Session.set_data_sources([_entry("m-terrain", "terrain"), _entry("z-imagery", "imagery")] as Array[Dictionary])
	Session.set_context_data_sources([_entry("c-water", "water")] as Array[Dictionary])
	var ids: Array = []
	for entry: Dictionary in Session.data_sources():
		ids.append(String(entry["source_id"]))
	assert_array(ids).is_equal(["m-terrain", "c-water", "z-imagery"])


func test_a_terrain_entry_wins_over_a_context_entry_with_the_same_source_id() -> void:
	Session.set_data_sources([_entry("shared", "terrain", "terrain credit")] as Array[Dictionary])
	Session.set_context_data_sources([_entry("shared", "buildings", "context credit")] as Array[Dictionary])
	var entries := Session.data_sources()
	assert_int(entries.size()).is_equal(1)
	assert_str(String(entries[0]["attribution"])).is_equal("terrain credit")


func test_a_context_entry_keeps_its_copyright_link_through_the_merge() -> void:
	var osm := _entry("osm", "buildings", "© OpenStreetMap contributors")
	osm["link"] = "https://www.openstreetmap.org/copyright"
	Session.set_context_data_sources([osm] as Array[Dictionary])
	var entries := Session.data_sources()
	assert_int(entries.size()).is_equal(1)
	assert_str(String(entries[0]["link"])).is_equal("https://www.openstreetmap.org/copyright")


func test_setting_the_context_sources_emits_only_when_they_change_and_stores_a_copy() -> void:
	var entries: Array[Dictionary] = [_entry("c", "water")]
	Session.set_context_data_sources(entries)
	assert_int(_emitted).is_equal(1)
	Session.set_context_data_sources([_entry("c", "water")] as Array[Dictionary])
	assert_int(_emitted).is_equal(1)
	entries[0]["name"] = "changed after the call"
	assert_str(String(Session.data_sources()[0]["name"])).is_equal("Source c")


func test_the_context_sources_are_dropped_with_the_project_caches_without_a_signal() -> void:
	Session.set_context_data_sources([_entry("c", "water")] as Array[Dictionary])
	_emitted = 0
	Session._drop_project_caches()
	assert_array(Session.data_sources()).is_empty()
	assert_int(_emitted).is_equal(0)

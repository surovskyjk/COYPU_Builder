extends GdUnitTestSuite
## The confirmation before an online source is fetched again (T-156 B2, fix round 1): the server as scheme and host only, the area the stored
## request names (validated, with the alignment by name and the station range as km), and what it offers: Fetch, Open Settings…, Retry, or
## nothing but Cancel while an import runs. Cancel, Escape and the close box send nothing.

const _BOX := {"type": "bbox", "min_e": 1.0, "min_n": 2.0, "max_e": 30.0, "max_n": 40.0}
const _UNKNOWN := "the area stored with this source"

var _dialog: ProviderReimportDialog
var _confirmed: PackedStringArray = PackedStringArray()
var _settings_asked := 0
var _retried: PackedStringArray = PackedStringArray()


func before_test() -> void:
	_dialog = ProviderReimportDialog.new()
	add_child(_dialog)
	auto_free(_dialog)
	_dialog.fetch_confirmed.connect(_record_confirmed)
	_dialog.settings_requested.connect(_record_settings)
	_dialog.retry_requested.connect(_record_retry)
	_confirmed = PackedStringArray()
	_settings_asked = 0
	_retried = PackedStringArray()


func _record_confirmed(source_id: String) -> void:
	_confirmed.append(source_id)


func _record_settings() -> void:
	_settings_asked += 1


func _record_retry(source_id: String) -> void:
	_retried.append(source_id)


func _area(clip: Variant, alignments: Array[Dictionary] = []) -> String:
	return ProviderReimportDialog.area_text({"clip": clip}, alignments)


func test_the_server_is_shown_as_scheme_and_host_only() -> void:
	assert_str(ProviderReimportDialog.scheme_and_host("https://overpass-api.de/api/interpreter")).is_equal("https://overpass-api.de")
	assert_str(ProviderReimportDialog.scheme_and_host("http://localhost:8080/x?key=secret#frag")).is_equal("http://localhost:8080")
	assert_str(ProviderReimportDialog.scheme_and_host("ftp://example.test/")).is_empty()
	assert_str(ProviderReimportDialog.scheme_and_host("https://user:secret@example.test/")).is_empty()
	assert_str(ProviderReimportDialog.scheme_and_host("")).is_empty()


func test_a_request_with_no_clip_gets_the_default_corridor() -> void:
	assert_str(ProviderReimportDialog.area_text({})).is_equal("the default corridor around the track")


func test_a_corridor_names_its_buffer_and_the_track() -> void:
	assert_str(_area({"type": "corridor", "buffer_m": 250.0})).is_equal("a corridor of 250 m around the track")


## Probe B (fix round 1, item 5): the buffer, the alignment and the station range come from the validated stored request.
func test_a_corridor_names_its_alignment_by_name_when_it_is_stored_and_known() -> void:
	var alignments: Array[Dictionary] = [{"id": "a-1", "name": "Harbour spur"}]
	var clip := {"type": "corridor", "buffer_m": 300.0, "alignment_ids": ["a-1"]}
	assert_str(_area(clip, alignments)).is_equal("a corridor of 300 m around “Harbour spur”")


func test_a_stored_alignment_that_is_no_longer_listed_falls_back_to_the_track() -> void:
	var clip := {"type": "corridor", "buffer_m": 300.0, "alignment_ids": ["gone"]}
	assert_str(_area(clip, [{"id": "a-1", "name": "Harbour spur"}])).is_equal("a corridor of 300 m around the track")


func test_several_stored_alignments_are_counted_not_named() -> void:
	var clip := {"type": "corridor", "buffer_m": 300.0, "alignment_ids": ["a-1", "a-2"]}
	assert_str(_area(clip)).is_equal("a corridor of 300 m around 2 alignments")


func test_a_stored_station_range_is_named_in_km_as_the_timeline_shows_it() -> void:
	var clip := {"type": "corridor", "buffer_m": 300.0, "alignment_ids": ["a-1"], "station_from": 1000.0, "station_to": 2500.0}
	assert_str(_area(clip, [{"id": "a-1", "name": "Harbour spur"}])) \
		.is_equal("a corridor of 300 m around “Harbour spur” from km 1.000 to km 2.500")


func test_a_box_is_named_by_its_extent_in_project_units() -> void:
	assert_str(_area(_BOX)).is_equal("a box 29 by 38 project units (east by north)")


func test_a_clip_with_a_missing_or_wrong_field_is_named_as_stored_and_never_with_numbers() -> void:
	var broken: Array[Variant] = [
		"text",
		{"type": "unknown"},
		{"type": "corridor"},
		{"type": "corridor", "buffer_m": 0.0},
		{"type": "corridor", "buffer_m": -5.0},
		{"type": "corridor", "buffer_m": 5000.5},
		{"type": "corridor", "buffer_m": "250"},
		{"type": "corridor", "buffer_m": INF},
		{"type": "corridor", "buffer_m": NAN},
		{"type": "corridor", "buffer_m": 250.0, "alignment_ids": "a-1"},
		{"type": "corridor", "buffer_m": 250.0, "alignment_ids": [1]},
		{"type": "corridor", "buffer_m": 250.0, "station_from": "1"},
		{"type": "corridor", "buffer_m": 250.0, "station_from": INF},
		{"type": "corridor", "buffer_m": 250.0, "alignment_ids": ["a-1", "a-2"], "station_from": 1.0},
		{"type": "corridor", "buffer_m": 250.0, "alignment_ids": ["a-1"], "station_from": 2000.0, "station_to": 1000.0},
		{"type": "bbox", "min_e": 1.0, "min_n": 2.0, "max_e": 30.0},
		{"type": "bbox", "min_e": 30.0, "min_n": 2.0, "max_e": 1.0, "max_n": 40.0},
		{"type": "bbox", "min_e": 1.0, "min_n": 2.0, "max_e": INF, "max_n": 40.0},
		{"type": "bbox", "min_e": "1", "min_n": 2.0, "max_e": 30.0, "max_n": 40.0},
	]
	for clip: Variant in broken:
		assert_str(_area(clip)).append_failure_message(str(clip)).is_equal(_UNKNOWN)
	assert_str(ProviderReimportDialog.area_text({"clip": "text"})).is_equal(_UNKNOWN)


## The reviewer's four probe cases (fix round 2, S12): a box whose extent is infinite, a box whose extent is beyond 1e7, a station beyond 1e7 m
## and a buffer under 0.5 m. Each gives the stored-area sentence: no "inf", no 31-digit number, no 300-digit km, no "0 m".
func test_the_area_line_never_shows_a_non_finite_or_out_of_range_number() -> void:
	var probes: Array[Variant] = [
		{"type": "bbox", "min_e": -1e308, "min_n": 2.0, "max_e": 1e308, "max_n": 40.0},
		{"type": "bbox", "min_e": 0.0, "min_n": 2.0, "max_e": 1e30, "max_n": 40.0},
		{"type": "bbox", "min_e": -9000000.0, "min_n": 2.0, "max_e": 9000000.0, "max_n": 40.0},
		{"type": "bbox", "min_e": 1.0, "min_n": 2.0, "max_e": 30.0, "max_n": 1e7 + 1.0},
		{"type": "corridor", "buffer_m": 250.0, "alignment_ids": ["a-1"], "station_from": 1e300},
		{"type": "corridor", "buffer_m": 250.0, "alignment_ids": ["a-1"], "station_from": 1000.0, "station_to": 1e7 + 1.0},
		{"type": "corridor", "buffer_m": 0.4},
		{"type": "corridor", "buffer_m": 0.0499},
	]
	for clip: Variant in probes:
		var words := _area(clip)
		assert_str(words).append_failure_message(str(clip) + " gave " + words).is_equal(_UNKNOWN)
		assert_bool(words.contains("inf") or words.contains("nan") or words.contains("e+") or words.contains("0 m")).is_false()
	# The widest values still described: a box and a station range at the limit are shown.
	assert_str(_area({"type": "bbox", "min_e": -5000000.0, "min_n": 2.0, "max_e": 5000000.0, "max_n": 40.0})) \
		.is_equal("a box 10000000 by 38 project units (east by north)")
	assert_str(_area({"type": "corridor", "buffer_m": 0.5})).is_equal("a corridor of 1 m around the track")


## The server goes on its own line, so a wrapped confirmation never breaks an address after "https://" (fix round 2, S14).
func test_the_server_is_set_on_its_own_line_in_the_confirmation() -> void:
	_dialog.ask("b-cuzk", "Buildings", "https://services.cuzk.gov.cz", "a corridor of 300 m around the track")
	assert_str(_dialog.dialog_text).contains("from:\nhttps://services.cuzk.gov.cz?")


## A provider this version of Builder does not know: the dialog names it and says the source cannot be fetched again. It offers Cancel only,
## with no area line and no kept-data line, because nothing will be fetched (fix round 2, S2, state (b)).
func test_an_unknown_provider_names_its_id_offers_cancel_only_and_no_fetch() -> void:
	_dialog.ask("b-future", "Future buildings", "", "a corridor of 300 m around the track", ProviderReimportDialog.Offer.UNKNOWN, "future-provider")
	assert_bool(_dialog.visible).is_true()
	assert_bool(_dialog.get_ok_button().visible).is_false()
	assert_bool(_dialog.get_settings_button().visible).is_false()
	assert_bool(_dialog.get_retry_button().visible).is_false()
	assert_bool(_dialog.get_cancel_button().visible).is_true()
	assert_str(_dialog.dialog_text).contains("does not know the provider “future-provider”, so “Future buildings” cannot be fetched again.") \
		.contains("Update Builder, or remove the source from the project.").not_contains("Area:").not_contains("keeps its current data")
	assert_str(_dialog.dialog_text).not_contains("did not answer").not_contains("Retry")
	_dialog.canceled.emit()
	_dialog.hide()
	assert_array(Array(_confirmed)).is_empty()


## The backend did not answer and the unknown provider are said differently (fix round 2, S2): their sentences never match.
func test_the_backend_did_not_answer_and_the_unknown_provider_are_not_the_same_sentence() -> void:
	var unanswered := ProviderReimportDialog.lead_text(ProviderReimportDialog.Offer.RETRY, "Buildings", "")
	var unknown := ProviderReimportDialog.lead_text(ProviderReimportDialog.Offer.UNKNOWN, "Buildings", "", "future-provider")
	assert_str(unanswered).contains("did not answer").not_contains("does not know")
	assert_str(unknown).contains("does not know the provider “future-provider”").not_contains("did not answer")


func test_an_ordinary_provider_names_source_server_and_area_and_fetch_confirms() -> void:
	_dialog.ask("b-osm", "OpenStreetMap", "https://overpass-api.de", "a corridor of 250 m around the track")
	assert_bool(_dialog.visible).is_true()
	assert_str(_dialog.dialog_text).contains("“OpenStreetMap”").contains("https://overpass-api.de")
	assert_str(_dialog.dialog_text).contains("Area: a corridor of 250 m around the track.")
	assert_bool(_dialog.get_ok_button().visible).is_true()
	assert_bool(_dialog.get_ok_button().text == "Fetch").is_true()
	assert_bool(_dialog.get_settings_button().visible).is_false()
	assert_bool(_dialog.get_retry_button().visible).is_false()
	assert_bool(_dialog.get_cancel_button().has_focus()).is_true()
	_dialog.confirmed.emit()
	assert_array(Array(_confirmed)).contains_exactly(["b-osm"])
	assert_int(_settings_asked).is_equal(0)


func test_overpass_with_no_valid_server_offers_open_settings_and_no_fetch() -> void:
	_dialog.ask("b-osm", "OpenStreetMap", "", "the default corridor around the track", ProviderReimportDialog.Offer.OPEN_SETTINGS)
	assert_bool(_dialog.get_ok_button().visible).is_false()
	assert_bool(_dialog.get_settings_button().visible).is_true()
	assert_bool(_dialog.get_retry_button().visible).is_false()
	assert_str(_dialog.dialog_text).contains("No server is set")
	assert_str(_dialog.dialog_text).not_contains("https://")
	_dialog.custom_action.emit(&"open_settings")
	assert_int(_settings_asked).is_equal(1)
	assert_array(Array(_confirmed)).is_empty()
	assert_bool(_dialog.visible).is_false()


## A provider whose server the backend did not give offers Retry, never Fetch: the dialog says the backend did not answer (item 6).
func test_a_provider_without_a_server_says_the_backend_did_not_answer_and_offers_retry_not_fetch() -> void:
	_dialog.ask("b-cuzk", "Buildings", "", "a corridor of 300 m around the track", ProviderReimportDialog.Offer.RETRY)
	assert_bool(_dialog.get_ok_button().visible).is_false()
	assert_bool(_dialog.get_settings_button().visible).is_false()
	assert_bool(_dialog.get_retry_button().visible).is_true()
	assert_str(_dialog.dialog_text).contains("The calculation service did not answer").not_contains("Settings")
	_dialog.custom_action.emit(&"retry")
	assert_array(Array(_retried)).contains_exactly(["b-cuzk"])
	assert_array(Array(_confirmed)).is_empty()
	assert_int(_settings_asked).is_equal(0)


## While an import runs, the dialog offers no Fetch and no Retry, only Cancel, and says why (item 3).
func test_while_an_import_runs_it_offers_no_fetch_and_says_why() -> void:
	_dialog.ask("b-osm", "OpenStreetMap", "", "a corridor of 300 m around the track", ProviderReimportDialog.Offer.BUSY)
	assert_bool(_dialog.get_ok_button().visible).is_false()
	assert_bool(_dialog.get_settings_button().visible).is_false()
	assert_bool(_dialog.get_retry_button().visible).is_false()
	assert_str(_dialog.dialog_text).contains("The import is running").not_contains("Area:")


func test_cancel_and_the_close_box_send_nothing() -> void:
	_dialog.ask("b-osm", "OpenStreetMap", "https://overpass-api.de", "the default corridor around the track")
	_dialog.canceled.emit()
	_dialog.hide()
	assert_array(Array(_confirmed)).is_empty()
	assert_int(_settings_asked).is_equal(0)
	assert_str(_dialog.source_id()).is_equal("b-osm")


## A real Escape key event (fix round 1, item 14): it cancels the dialog and sends nothing.
func test_a_real_escape_key_event_cancels_and_sends_nothing() -> void:
	_dialog.ask("b-osm", "OpenStreetMap", "https://overpass-api.de", "the default corridor around the track")
	var cancels: Array = []
	var listener := func() -> void: cancels.append(true)
	_dialog.canceled.connect(listener)
	var escape := InputEventKey.new()
	escape.keycode = KEY_ESCAPE
	escape.physical_keycode = KEY_ESCAPE
	escape.pressed = true
	Input.parse_input_event(escape)
	for _frame in 3:
		await get_tree().process_frame
	_dialog.canceled.disconnect(listener)
	assert_array(cancels).has_size(1)
	assert_array(Array(_confirmed)).is_empty()
	assert_int(_settings_asked).is_equal(0)
	assert_bool(_dialog.visible).is_false()

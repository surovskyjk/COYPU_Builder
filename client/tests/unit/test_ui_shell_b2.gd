extends GdUnitTestSuite
## The shell's re-import of an online source and its fly-to framing (T-156 B2, fix round 1). The presets are chosen through the settings and
## applied by the shell, and each is asserted to be in effect. The confirmation names the provider's own server, or for Overpass the server
## Settings hold, and offers Open Settings… only for an Overpass server Settings refuse; a provider whose server the backend did not give
## offers Retry, never Fetch; a confirmed Fetch runs straight away. A fly-to frames its target in the widest free band of the view. The
## Data sources popover is opaque and sized after a layout pass in both presets. The backend answers through the source and context seams.

const _SHELL_SCENE := "res://addons/coypu_shell/ui/shell/ui_shell.tscn"
const _ENGINEERING := &"engineering"
const _SANDBOX := &"sandbox"
const _PRESETS := [&"engineering", &"sandbox"]
const _SIZES := [Vector2i(1280, 720), Vector2i(1600, 900)]
const _CHANGES := {
	"added": [], "changed": [], "removed": [], "added_count": 1, "changed_count": 0, "removed_count": 0,
	"unchanged_count": 4, "orphaned_count": 0, "orphaned_overrides": [], "truncated": false,
}

var _replies: Dictionary = {}
var _details: Dictionary = {}
var _shell: UiShell


func before_test() -> void:
	_replies = {}
	_details = {}
	EventBus.source_list_changed.emit()
	Session.set_source_request_override(_source_seam)
	Session.set_context_request_override(_context_seam)


func after_test() -> void:
	if is_instance_valid(_shell):
		# The windows the test opened are hidden before the shell is freed: a visible window freed under the viewport is an engine error.
		var confirmation := _shell.find_child("ProviderReimportDialog", true, false) as Window
		if confirmation != null:
			confirmation.hide()
		_shell.close_dialogs()
	_shell = null
	await get_tree().process_frame
	await get_tree().process_frame
	Session.set_source_request_override(Callable())
	Session.set_context_request_override(Callable())
	EventBus.source_list_changed.emit()
	Session.set_data_sources([] as Array[Dictionary])
	get_window().size = Vector2i(64, 64)


func _res(result: Dictionary) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.result = result
	envelope.blobs = {}
	return envelope


func _err(code: String) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "err"
	envelope.error = {"code": code, "message": "The backend refused."}
	envelope.blobs = {}
	return envelope


func _source_seam(method: String, params: Dictionary) -> Variant:
	if method == "source.get":
		return _res(_details.get(String(params["source_id"]), {}))
	if method == "import.formats":
		return _replies.get(method, _res({"readers": [], "providers": []}))
	return _replies.get(method, _res({"sources": []}))


func _context_seam(_method: String, _params: Dictionary) -> IpcEnvelope:
	return _res({"overrides": []})


func _provider_detail(source_id: String, provider_id: String, query_text: String) -> void:
	_details[source_id] = {"id": source_id, "kind": "buildings", "name": "OpenStreetMap", "format_id": "overpass", "settings": {},
		"origin": {"type": "provider", "provider_id": provider_id, "query": query_text, "sha256": []}}


func _providers(servers: Dictionary) -> void:
	var listed: Array = []
	for provider_id: String in servers:
		listed.append({"provider_id": provider_id, "title": provider_id, "kinds": ["buildings"], "server": servers[provider_id],
			"default_query": {}, "description": "", "licence": "", "notices": [], "suffixes": []})
	_replies["import.formats"] = _res({"readers": [], "providers": listed})


## The shell with `preset_id` chosen as the Settings dialog chooses it (the settings' preset, then [method UiShell.apply_preset], which the
## dialog's selection runs after saving the setting). The preset in effect is asserted before anything is measured (fix round 1, item 1).
func _shell_in(size: Vector2i, preset_id: StringName) -> UiShell:
	get_window().size = size
	var host := Control.new()
	host.set_anchors_preset(Control.PRESET_TOP_LEFT)
	host.size = Vector2(size)
	add_child(host)
	auto_free(host)
	_shell = (load(_SHELL_SCENE) as PackedScene).instantiate() as UiShell
	host.add_child(_shell)
	await get_tree().process_frame
	await get_tree().process_frame
	_shell._settings.set_preset_id(preset_id)
	_shell.apply_preset(preset_id, _shell._settings.panel_opacity())
	await get_tree().process_frame
	await get_tree().process_frame
	assert_str(String(_shell.active_preset_id())).append_failure_message("the preset in effect is not %s" % preset_id) \
		.is_equal(String(preset_id))
	return _shell


func _confirmation() -> ProviderReimportDialog:
	return _shell.find_child("ProviderReimportDialog", true, false) as ProviderReimportDialog


func test_an_ordinary_provider_names_its_own_server_and_its_area() -> void:
	await _shell_in(Vector2i(1280, 720), _ENGINEERING)
	_provider_detail("b-cuzk", "cuzk-buildings", JSON.stringify({"clip": {"type": "corridor", "buffer_m": 300.0}}))
	_providers({"cuzk-buildings": "https://provider.test"})
	await _shell.call("_on_reimport_requested", "b-cuzk")
	var dialog := _confirmation()
	assert_bool(dialog.visible).is_true()
	assert_str(dialog.dialog_text).contains("https://provider.test").contains("a corridor of 300 m around the track")
	assert_bool(dialog.get_ok_button().visible).is_true()


func test_overpass_names_the_scheme_and_host_of_the_server_settings_hold() -> void:
	await _shell_in(Vector2i(1280, 720), _ENGINEERING)
	_shell._settings.set_overpass_endpoint("https://overpass.test/api/interpreter")
	_provider_detail("b-osm", "osm-overpass", JSON.stringify({"clip": {"type": "corridor", "buffer_m": 250.0}}))
	await _shell.call("_on_reimport_requested", "b-osm")
	var dialog := _confirmation()
	assert_str(dialog.dialog_text).contains("https://overpass.test").not_contains("/api/interpreter")
	assert_bool(dialog.get_ok_button().visible).is_true()


## Overpass with a server Settings refuse: no Fetch is ever offered, only Open Settings… (fix round 1, item 11). The address is plain http to
## a host, which scheme_and_host would name but UserSettings.overpass_refusal refuses, so the refusal check itself is what is tested.
func test_overpass_with_no_valid_server_offers_open_settings_instead_of_fetch() -> void:
	await _shell_in(Vector2i(1280, 720), _ENGINEERING)
	_shell._settings.set("_overpass_endpoint", "http://overpass.test/api/interpreter")
	_provider_detail("b-osm", "osm-overpass", JSON.stringify({"clip": {"type": "corridor", "buffer_m": 250.0}}))
	await _shell.call("_on_reimport_requested", "b-osm")
	var dialog := _confirmation()
	assert_bool(dialog.visible).is_true()
	assert_bool(dialog.get_ok_button().visible).is_false()
	assert_bool(dialog.get_settings_button().visible).is_true()
	assert_str(dialog.dialog_text).contains("No server is set")


## A provider list that did not answer (the call failed or timed out) leaves the server unknown: the confirmation says the backend did not
## answer, offers Retry and no Fetch, and Retry asks the backend again (fix round 1, item 6; fix round 2, S2, state (a)).
func test_a_provider_list_that_did_not_answer_offers_retry_and_no_fetch() -> void:
	await _shell_in(Vector2i(1280, 720), _ENGINEERING)
	_provider_detail("b-cuzk", "cuzk-buildings", JSON.stringify({"clip": {"type": "corridor", "buffer_m": 300.0}}))
	_replies["import.formats"] = _err("E_INTERNAL")
	await _shell.call("_on_reimport_requested", "b-cuzk")
	var dialog := _confirmation()
	assert_bool(dialog.visible).is_true()
	assert_bool(dialog.get_ok_button().visible).is_false()
	assert_bool(dialog.get_settings_button().visible).is_false()
	assert_bool(dialog.get_retry_button().visible).is_true()
	assert_str(dialog.dialog_text).contains("The backend did not answer").not_contains("does not know").not_contains("Settings")
	_providers({"cuzk-buildings": "https://provider.test"})
	dialog.custom_action.emit(&"retry")
	await get_tree().process_frame
	await get_tree().process_frame
	assert_bool(dialog.visible).is_true()
	assert_bool(dialog.get_ok_button().visible).is_true()
	assert_str(dialog.dialog_text).contains("https://provider.test")


## A provider the list answered without is one this version of Builder does not know (fix round 2, S2, state (b)): the confirmation names its
## id, says the source cannot be fetched again, suggests updating Builder or removing the source, and offers Cancel only. Retry would ask the
## same list the same question, so it is not offered, and the backend-did-not-answer sentence is not shown.
func test_a_provider_the_list_does_not_know_offers_cancel_only_and_names_it() -> void:
	await _shell_in(Vector2i(1280, 720), _ENGINEERING)
	_provider_detail("b-future", "future-provider", JSON.stringify({"clip": {"type": "corridor", "buffer_m": 300.0}}))
	_providers({"cuzk-buildings": "https://provider.test"})
	await _shell.call("_on_reimport_requested", "b-future")
	var dialog := _confirmation()
	assert_bool(dialog.visible).is_true()
	assert_bool(dialog.get_ok_button().visible).is_false()
	assert_bool(dialog.get_settings_button().visible).is_false()
	assert_bool(dialog.get_retry_button().visible).is_false()
	assert_bool(dialog.get_cancel_button().visible).is_true()
	assert_str(dialog.dialog_text).contains("does not know the provider “future-provider”").contains("cannot be fetched again") \
		.contains("Update Builder").contains("remove the source").not_contains("did not answer").not_contains("Fetch today")


## A provider the list gives with no server is not fetchable either: it is told as the unknown provider, never offered Fetch with an empty
## server (fix round 2, S2).
func test_a_provider_listed_with_no_server_is_told_as_unknown_and_offers_no_fetch() -> void:
	await _shell_in(Vector2i(1280, 720), _ENGINEERING)
	_provider_detail("b-cuzk", "cuzk-buildings", JSON.stringify({"clip": {"type": "corridor", "buffer_m": 300.0}}))
	_providers({"cuzk-buildings": ""})
	await _shell.call("_on_reimport_requested", "b-cuzk")
	var dialog := _confirmation()
	assert_bool(dialog.get_ok_button().visible).is_false()
	assert_bool(dialog.get_retry_button().visible).is_false()
	assert_str(dialog.dialog_text).contains("does not know the provider “cuzk-buildings”")


## The state of the provider list is read apart from its contents: a failed call is reported as no answer, an answered list without the provider
## as no such provider (fix round 2, S2). The session's read says which one it was.
func test_the_provider_catalogue_read_tells_a_failed_call_from_an_answered_list() -> void:
	_replies["import.formats"] = _err("E_INTERNAL")
	var failed: Dictionary = await Session.read_provider_catalogue()
	assert_bool(bool(failed["answered"])).is_false()
	assert_int((failed["providers"] as Array).size()).is_equal(0)
	_providers({})
	var answered: Dictionary = await Session.read_provider_catalogue()
	assert_bool(bool(answered["answered"])).is_true()
	assert_int((answered["providers"] as Array).size()).is_equal(0)


## While an import runs the confirmation offers no Fetch and says why (fix round 1, item 3).
func test_a_provider_fetch_asked_while_an_import_runs_offers_no_fetch() -> void:
	await _shell_in(Vector2i(1280, 720), _ENGINEERING)
	_provider_detail("b-cuzk", "cuzk-buildings", JSON.stringify({"clip": {"type": "corridor", "buffer_m": 300.0}}))
	_providers({"cuzk-buildings": "https://provider.test"})
	_shell._import_dialog.set("_import_running", true)
	await _shell.call("_on_reimport_requested", "b-cuzk")
	var dialog := _confirmation()
	assert_bool(dialog.visible).is_true()
	assert_bool(dialog.get_ok_button().visible).is_false()
	assert_str(dialog.dialog_text).contains("The import is running")


## A confirmed Fetch runs at once, with the Overpass endpoint of Settings passed on and no other provider given one (item 11).
func test_a_confirmed_overpass_fetch_passes_the_settings_endpoint_and_the_run_has_no_wizard() -> void:
	await _shell_in(Vector2i(1280, 720), _ENGINEERING)
	_shell._settings.set_overpass_endpoint("https://overpass.test/api/interpreter")
	_provider_detail("b-osm", "osm-overpass", JSON.stringify({"clip": {"type": "corridor", "buffer_m": 250.0}}))
	var sent: Array = []
	_shell._import_dialog.requester = func(method: String, params: Dictionary) -> IpcEnvelope:
		if method == "import.run":
			sent.append(params)
		return _err("E_NOT_FOUND")
	await _shell.call("_on_provider_fetch_confirmed", "b-osm")
	assert_int(sent.size()).is_equal(1)
	assert_str(String((sent[0] as Dictionary)["query"]["endpoint"])).is_equal("https://overpass.test/api/interpreter")
	assert_int(int(_shell._import_dialog.get("_step"))).is_not_equal(ImportDialog.STEP_SOURCE)


func test_a_confirmed_fetch_of_another_provider_sends_no_endpoint() -> void:
	await _shell_in(Vector2i(1280, 720), _ENGINEERING)
	_shell._settings.set_overpass_endpoint("https://overpass.test/api/interpreter")
	_provider_detail("b-cuzk", "cuzk-buildings", JSON.stringify({"clip": {"type": "corridor", "buffer_m": 300.0}}))
	_providers({"cuzk-buildings": "https://provider.test"})
	var sent: Array = []
	_shell._import_dialog.requester = func(method: String, params: Dictionary) -> IpcEnvelope:
		if method == "import.run":
			sent.append(params)
		return _err("E_NOT_FOUND")
	await _shell.call("_on_provider_fetch_confirmed", "b-cuzk")
	assert_int(sent.size()).is_equal(1)
	assert_bool((sent[0] as Dictionary)["query"].has("endpoint")).is_false()


func test_a_stored_request_that_cannot_be_read_opens_no_confirmation() -> void:
	await _shell_in(Vector2i(1280, 720), _ENGINEERING)
	_provider_detail("b-cuzk", "cuzk-buildings", "not json")
	await _shell.call("_on_reimport_requested", "b-cuzk")
	assert_bool(_confirmation().visible).is_false()


func test_a_re_import_reads_the_project_warnings_again() -> void:
	await _shell_in(Vector2i(1280, 720), _ENGINEERING)
	Session.replace_project({"project_id": "p-b2", "crs": "EPSG:5514", "name": "B2", "base_point": {"easting": 1.0, "northing": 2.0,
		"height": 3.0}, "path": null, "dirty": false, "alignments": []}, PackedStringArray(["Source 'Harbour' is unavailable."]))
	assert_int(Session.project_warnings().size()).is_equal(1)
	_replies["project.get"] = _res({"warnings": []})
	await _shell.call("_on_reimported", {"name": "Harbour"}, [])
	assert_bool(Session.project_warnings().is_empty()).is_true()


## The preset chosen in the settings is the one in effect, with its own theme (fix round 1, item 1).
func test_the_preset_chosen_in_settings_is_applied_with_its_own_theme() -> void:
	for preset_id: StringName in _PRESETS:
		await _shell_in(Vector2i(1280, 720), preset_id)
		var expected := "res://addons/coypu_shell/ui/theme/sandbox_theme.tres" if preset_id == _SANDBOX else "res://addons/coypu_shell/ui/theme/engineering_theme.tres"
		assert_str(_shell.theme.resource_path).is_equal(expected)
		_shell.close_dialogs()
		_shell = null


## The screen offset puts the target at the centre of the widest free band of the view, which is the view left of the report here.
## The band is measured on the view's centre line, where the fly-to target is held; the target lies inside the band, within a tenth of
## its width from the band's centre, and outside every chrome rectangle and the report (fix round 1, item 2).
func test_a_fly_to_frames_its_target_in_the_widest_free_band_in_both_presets_and_sizes() -> void:
	for size: Vector2i in _SIZES:
		for preset_id: StringName in _PRESETS:
			await _shell_in(size, preset_id)
			_shell.call("_show_change_report", "Harbour", _CHANGES, [] as Array[Dictionary], true)
			await get_tree().process_frame
			var view := _shell.view_rect()
			var covered := _shell._change_report.covered_rect()
			var label := "%s %s" % [str(size), preset_id]
			assert_float(covered.size.x).append_failure_message("the report is not shown: " + label).is_greater(0.0)
			var blocked := _shell.docked_chrome_rects()
			blocked.append(covered)
			var line := view.get_center().y
			var band := UiShell.widest_free_span(view, blocked, line)
			var target := Vector2(view.get_center().x + float(_shell.call("_framing_offset_px")), line)
			assert_float(band.y - band.x).append_failure_message("no free band: " + label).is_greater(0.0)
			assert_float(target.x).append_failure_message("%s: target %.1f outside band %s" % [label, target.x, str(band)]) \
				.is_greater_equal(band.x).is_less_equal(band.y)
			assert_float(absf(target.x - (band.x + band.y) * 0.5)).append_failure_message("%s: target off the band centre" % label) \
				.is_less_equal((band.y - band.x) * 0.1)
			for rect: Rect2 in blocked:
				assert_bool(rect.has_point(target)).append_failure_message("%s: target inside %s" % [label, str(rect)]).is_false()
			_shell.close_dialogs()
			_shell = null


## Sandbox floats its panels over the view, so a fly-to with no report open still keeps its target clear of them (fix round 1, item 2).
func test_without_a_report_in_sandbox_the_target_stays_clear_of_the_floating_cards() -> void:
	for size: Vector2i in _SIZES:
		await _shell_in(size, _SANDBOX)
		var view := _shell.view_rect()
		var blocked := _shell.docked_chrome_rects()
		var target := Vector2(view.get_center().x + float(_shell.call("_framing_offset_px")), view.get_center().y)
		for rect: Rect2 in blocked:
			assert_bool(rect.has_point(target)).append_failure_message("%s: target inside %s" % [str(size), str(rect)]).is_false()
		_shell.close_dialogs()
		_shell = null


## A report that crosses the fly-to line makes the cards matter. At 1000 × 600 the report's left edge (291) leaves the framing with no cards
## at a centre (145.5) under the Layers card; the target must sit in the free gap between that card and the report, at its middle, clear of
## every rectangle. At 1280 × 540 the card-free centre (285.5) is off the gap's middle, not under the card. At 1280 × 720 and 1600 × 900 the
## report sits above the line, so the cards change nothing there (fix round 1, item 2).
func test_a_fly_to_with_a_report_across_its_line_clears_the_floating_cards_in_sandbox() -> void:
	var cases: Array[Array] = [[Vector2i(1000, 600), true], [Vector2i(1280, 540), false]]
	for scenario: Array in cases:
		var size: Vector2i = scenario[0]
		await _shell_in(size, _SANDBOX)
		_shell.call("_show_change_report", "Harbour", _CHANGES, [] as Array[Dictionary], true)
		await get_tree().process_frame
		var view := _shell.view_rect()
		var covered := _shell._change_report.covered_rect()
		var line := view.get_center().y
		var label := str(size)
		assert_bool(covered.position.y <= line and covered.end.y > line).append_failure_message(label + ": the report does not cross the line") \
			.is_true()
		var without_cards: Array[Rect2] = [covered]
		var naive_band := UiShell.widest_free_span(view, without_cards, line)
		var naive := Vector2(view.get_center().x + (naive_band.x + naive_band.y) * 0.5 - view.get_center().x, line)
		var blocked := _shell.docked_chrome_rects()
		blocked.append(covered)
		var band := UiShell.widest_free_span(view, blocked, line)
		var target := Vector2(view.get_center().x + float(_shell.call("_framing_offset_px")), line)
		assert_float(band.y - band.x).append_failure_message(label + ": no free band").is_greater(0.0)
		assert_float(target.x).append_failure_message("%s: target %.1f outside the free band %s" % [label, target.x, str(band)]) \
			.is_greater_equal(band.x).is_less_equal(band.y)
		assert_float(absf(target.x - (band.x + band.y) * 0.5)).append_failure_message("%s: target off the band centre" % label) \
			.is_less_equal((band.y - band.x) * 0.1)
		for rect: Rect2 in blocked:
			assert_bool(rect.has_point(target)).append_failure_message("%s: target inside %s" % [label, str(rect)]).is_false()
		var naive_under_card := false
		for rect: Rect2 in _shell.docked_chrome_rects():
			naive_under_card = naive_under_card or rect.has_point(naive)
		assert_bool(naive_under_card).append_failure_message("%s: the card-free framing %s is not under a card" % [label, str(naive)]) \
			.is_equal(scenario[1])
		_shell.close_dialogs()
		_shell = null


func test_with_no_report_open_in_engineering_a_fly_to_holds_at_the_centre_as_before() -> void:
	await _shell_in(Vector2i(1280, 720), _ENGINEERING)
	assert_float(float(_shell.call("_framing_offset_px"))).is_equal(0.0)


## The widest band of the view on a line: the free gaps between the rectangles that cross the line, and nothing else.
func test_the_widest_free_band_is_the_widest_gap_on_the_line() -> void:
	var view := Rect2(0.0, 0.0, 1000.0, 600.0)
	var line := 300.0
	assert_vector(UiShell.widest_free_span(view, [], line)).is_equal(Vector2(0.0, 1000.0))
	var left_card := Rect2(0.0, 100.0, 300.0, 400.0)
	var right_card := Rect2(800.0, 100.0, 200.0, 400.0)
	var typed_left: Array[Rect2] = [left_card, right_card]
	assert_vector(UiShell.widest_free_span(view, typed_left, line)).is_equal(Vector2(300.0, 800.0))
	var overlapping: Array[Rect2] = [Rect2(0.0, 100.0, 500.0, 400.0), Rect2(400.0, 100.0, 400.0, 400.0)]
	assert_vector(UiShell.widest_free_span(view, overlapping, line)).is_equal(Vector2(800.0, 1000.0))
	var above_the_line: Array[Rect2] = [Rect2(300.0, 0.0, 400.0, 100.0)]
	assert_vector(UiShell.widest_free_span(view, above_the_line, line)).is_equal(Vector2(0.0, 1000.0))
	var everything: Array[Rect2] = [Rect2(-10.0, 0.0, 1100.0, 600.0)]
	assert_vector(UiShell.widest_free_span(view, everything, line)).is_equal(Vector2.ZERO)


## The band choice is the widest gap, not the first or the last one (fix round 2, S3). Each case has gaps of different widths, and the widest is
## the first, the last, or a middle gap, so a choice of any fixed position fails one of them.
func test_the_widest_band_is_chosen_among_two_and_three_gaps_of_different_widths() -> void:
	var view := Rect2(0.0, 0.0, 1000.0, 600.0)
	var line := 300.0
	# Two gaps: 0 to 100 and 300 to 1000. The widest is the last.
	var widest_last: Array[Rect2] = [Rect2(100.0, 100.0, 200.0, 400.0)]
	assert_vector(UiShell.widest_free_span(view, widest_last, line)).is_equal(Vector2(300.0, 1000.0))
	# Two gaps: 0 to 600 and 700 to 1000. The widest is the first.
	var widest_first: Array[Rect2] = [Rect2(600.0, 100.0, 100.0, 400.0)]
	assert_vector(UiShell.widest_free_span(view, widest_first, line)).is_equal(Vector2(0.0, 600.0))
	# Three gaps: 0 to 100, 200 to 500 and 600 to 750. The widest is the middle one.
	var widest_middle: Array[Rect2] = [Rect2(100.0, 100.0, 100.0, 400.0), Rect2(500.0, 100.0, 100.0, 400.0), Rect2(750.0, 100.0, 250.0, 400.0)]
	assert_vector(UiShell.widest_free_span(view, widest_middle, line)).is_equal(Vector2(200.0, 500.0))


## At the sizes the app can have, a fly-to clears every card, with a report that is dragged or long (fix round 2, S4). Without the cards the
## dragged case frames the target under the Layers card, so that case tells a card-aware framing from one that ignores the cards at a
## reachable size. The 60-row report crosses the fly-to line at 1280 × 720 and 1600 × 900; at 1280 × 720 it is dragged to the middle as well.
func test_a_fly_to_at_a_reachable_size_clears_every_card_with_a_long_or_dragged_report() -> void:
	var cases: Array[Array] = [[Vector2i(1280, 720), true, true], [Vector2i(1280, 720), false, false], [Vector2i(1600, 900), false, false]]
	for scenario: Array in cases:
		var size: Vector2i = scenario[0]
		var dragged: bool = scenario[1]
		var card_free_under_a_card: bool = scenario[2]
		await _shell_in(size, _SANDBOX)
		_shell.call("_show_change_report", "Harbour", _long_report(60), [] as Array[Dictionary], true)
		await get_tree().process_frame
		if dragged:
			# The report's left edge is at 429, the middle of the 1280 view (the window's position is its content origin, one px in).
			_shell._change_report.position = Vector2i(430, _shell._change_report.position.y)
			await get_tree().process_frame
		var view := _shell.view_rect()
		var covered := _shell._change_report.covered_rect()
		var line := view.get_center().y
		var label := "%s %s" % [str(size), "dragged" if dragged else "default"]
		assert_bool(covered.position.y <= line and covered.end.y > line).append_failure_message(label + ": the report does not cross the line") \
			.is_true()
		var blocked := _shell.docked_chrome_rects()
		blocked.append(covered)
		var band := UiShell.widest_free_span(view, blocked, line)
		var target := Vector2(view.get_center().x + float(_shell.call("_framing_offset_px")), line)
		assert_float(band.y - band.x).append_failure_message(label + ": no free band").is_greater(0.0)
		assert_float(target.x).append_failure_message("%s: target %.1f outside the widest band %s" % [label, target.x, str(band)]) \
			.is_greater_equal(band.x).is_less_equal(band.y)
		assert_float(absf(target.x - (band.x + band.y) * 0.5)).append_failure_message("%s: target off the band centre" % label) \
			.is_less_equal((band.y - band.x) * 0.1)
		for rect: Rect2 in blocked:
			assert_bool(rect.has_point(target)).append_failure_message("%s: target inside %s" % [label, str(rect)]).is_false()
		var without_cards: Array[Rect2] = [covered]
		var card_free_band := UiShell.widest_free_span(view, without_cards, line)
		var card_free := Vector2((card_free_band.x + card_free_band.y) * 0.5, line)
		var under_a_card := false
		for rect: Rect2 in _shell.docked_chrome_rects():
			under_a_card = under_a_card or rect.has_point(card_free)
		assert_bool(under_a_card).append_failure_message("%s: the card-free framing %s is under a card: %s" % [label, str(card_free), under_a_card]) \
			.is_equal(card_free_under_a_card)
		_shell.close_dialogs()
		_shell = null


## A report of `rows` added objects, each with an anchor, as the wire gives a change report (fix round 2, S4).
func _long_report(rows: int) -> Dictionary:
	var added: Array = []
	for index in rows:
		added.append({"id": "obj-%d" % index, "key": "building-%d" % index, "subclass": "building", "anchor": [1.0, 2.0, 3.0]})
	var report := _CHANGES.duplicate(true)
	report["added"] = added
	report["added_count"] = rows
	return report


## The Data sources popover is opaque in both presets, lists its six entries, and sits inside the window (fix round 1, item 10).
func test_the_data_sources_popover_is_opaque_and_lists_six_entries_in_both_presets() -> void:
	for preset_id: StringName in _PRESETS:
		await _shell_in(Vector2i(1280, 720), preset_id)
		var entries: Array[Dictionary] = []
		for index in 6:
			entries.append({"id": "b-%d" % index, "kind": "buildings", "name": "Building set %d" % index, "format_id": "geojson",
				"object_count": 1, "imported_at": "2026-12-01", "attribution": "", "licence": "", "surface_model": false,
				"available": true, "shown": true, "resolution_m": null, "read_only": []})
		Session.set_data_sources(entries)
		_shell.show_data_sources()
		for _frame in 4:
			await get_tree().process_frame
		var popover := _shell.get("_data_popover") as Window
		var scroll := _shell.get("_popover_scroll") as ScrollContainer
		var entries_box := _shell.get("_popover_entries") as Control
		assert_bool(popover.visible).is_true()
		var panel := popover.get_theme_stylebox("panel") as StyleBoxFlat
		assert_float(panel.bg_color.a).append_failure_message(String(preset_id) + ": the popover is translucent").is_equal(1.0)
		assert_float(scroll.custom_minimum_size.y).append_failure_message(String(preset_id) + ": list height is %.1f" % scroll.custom_minimum_size.y) \
			.is_greater_equal(entries_box.get_combined_minimum_size().y - 1.0)
		assert_float(float(popover.size.y)).append_failure_message(String(preset_id) + ": window is shorter than its list") \
			.is_greater_equal(scroll.custom_minimum_size.y)
		assert_int(popover.position.y).append_failure_message(String(preset_id) + ": popover leaves the window").is_greater_equal(0)
		assert_int(popover.position.y + popover.size.y).is_less_equal(int(get_window().size.y))
		assert_int(_shell.popover_texts().size()).is_greater_equal(6)
		_shell.close_data_sources()
		await get_tree().process_frame
		_shell = null


## A popover opened and closed in the same frame stays hidden on every later frame: the deferred open is dropped by the request counter, so a
## stale open cannot show it after its close (fix round 2, S5).
func test_a_data_sources_popover_closed_in_the_frame_it_opened_stays_hidden() -> void:
	for preset_id: StringName in _PRESETS:
		await _shell_in(Vector2i(1280, 720), preset_id)
		var popover := _shell.get("_data_popover") as Window
		_shell.show_data_sources()
		_shell.close_data_sources()
		for frame in 8:
			await get_tree().process_frame
			assert_bool(popover.visible).append_failure_message("%s: the popover is shown on frame %d after its close" % [String(preset_id), frame]) \
				.is_false()
		_shell.close_dialogs()
		_shell = null


## The popover is never visible at a size other than its final one. From the first frame it is shown, every frame it is visible has
## the same size and position, its six entries fit the list with no scroll, and it lies inside the window (fix round 1, item 10).
func test_the_data_sources_popover_is_never_visible_at_another_size_in_either_preset() -> void:
	for preset_id: StringName in _PRESETS:
		await _shell_in(Vector2i(1280, 720), preset_id)
		var entries: Array[Dictionary] = []
		for index in 6:
			entries.append({"id": "b-%d" % index, "kind": "buildings", "name": "Building set %d" % index, "format_id": "geojson",
				"object_count": 1, "imported_at": "2026-12-01", "attribution": "", "licence": "", "surface_model": false,
				"available": true, "shown": true, "resolution_m": null, "read_only": []})
		Session.set_data_sources(entries)
		var popover := _shell.get("_data_popover") as Window
		var scroll := _shell.get("_popover_scroll") as ScrollContainer
		var entries_box := _shell.get("_popover_entries") as Control
		_shell.show_data_sources()
		var shown: Array[Rect2i] = []
		var fits: Array[bool] = []
		var inside: Array[bool] = []
		for _frame in 12:
			await get_tree().process_frame
			if popover.visible:
				shown.append(Rect2i(popover.position, popover.size))
				fits.append(entries_box.size.y <= scroll.size.y + 1.0)
				var window_size := get_window().size
				inside.append(popover.position.x >= 0 and popover.position.y >= 0 and popover.position.x + popover.size.x <= window_size.x
					and popover.position.y + popover.size.y <= window_size.y)
		var label := String(preset_id)
		assert_int(shown.size()).append_failure_message(label + ": the popover was never shown").is_greater(0)
		if shown.is_empty():
			_shell.close_data_sources()
			await get_tree().process_frame
			_shell = null
			continue
		for rect: Rect2i in shown:
			assert_bool(rect == shown[0]).append_failure_message("%s: shown at %s then %s" % [label, str(shown[0]), str(rect)]).is_true()
		for fit: bool in fits:
			assert_bool(fit).append_failure_message(label + ": a shown frame has its list scrolled, not all six entries").is_true()
		for ok: bool in inside:
			assert_bool(ok).append_failure_message(label + ": a shown frame lies outside the window").is_true()
		assert_float(float(shown[0].size.y)).append_failure_message(label + ": popover taller than its cap").is_less_equal(
			float(_shell.call("_popover_cap")))
		_shell.close_data_sources()
		await get_tree().process_frame
		_shell = null

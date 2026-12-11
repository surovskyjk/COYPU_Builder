extends GdUnitTestSuite
## The guards of the re-import lifecycle (T-156 B1, fix round 1), each driven through the real control or entry point: the Inspector's hide
## toggle and Reset height keep what they must (hidden, height, note); Show again clears the hidden flag only; a refreshed listing drops the
## overrides it no longer has; a re-import with no change shows no report; a stale Layers menu read is dropped; a second Import while the
## overrides are read sends no second import.run; a locked re-import names its source, says "Re-import" and locks "Import as".

const _SHELL_SCENE := "res://addons/coypu_shell/ui/shell/ui_shell.tscn"
const _THEME := "res://addons/coypu_shell/ui/theme/engineering_theme.tres"
const _BUILDING := {
	"id": "b-1", "kind": "buildings", "subclass": "house", "source_id": "b-harbour", "source_name": "Harbour blocks",
	"height_m": 12.0, "height_rule": "floors", "foot_y": 0.5, "roof_y": 12.5,
	"inputs": {"floors": 4, "storey_m": 3.0, "attribute": "building:levels", "value": "4"},
}
const _NO_CHANGES := {
	"added": [], "changed": [], "removed": [], "added_count": 0, "changed_count": 0, "removed_count": 0,
	"unchanged_count": 14, "orphaned_count": 0, "orphaned_overrides": [], "truncated": false,
}
const _FILE_OBJECT := {"type": "file", "paths": ["b.geojson"], "sha256": ["0"]}

## An override the backend lists for the building: hidden, with its height and its note.
var _listing: Array = []
var _params: Dictionary = {}
var _runs: Array = []
var _status: PackedStringArray = PackedStringArray()
var _gate := Gate.new()
var _sources: Dictionary = {}
var _listed: Array = []


## A signal the test releases, to hold a request open.
class Gate extends RefCounted:
	signal fired


func before_test() -> void:
	_listing = []
	_params = {}
	_runs = []
	_status = PackedStringArray()
	_gate = Gate.new()
	_sources = {}
	Session.set_context_request_override(_context_seam)
	Session.set_source_request_override(_source_seam)
	EventBus.status_message.connect(_record_status)


func after_test() -> void:
	EventBus.status_message.disconnect(_record_status)
	Session.set_context_request_override(Callable())
	Session.set_source_request_override(Callable())
	Session.selection().clear()


func _record_status(text: String) -> void:
	_status.append(text)


func _res(result: Dictionary) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.result = result
	envelope.blobs = {}
	return envelope


func _err(message: String) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "err"
	envelope.error = {"code": "E_INTERNAL", "message": message}
	envelope.blobs = {}
	return envelope


## The backend's answers for the override calls: `context.override` echoes what was sent as the whole override, and `context.overrides`
## lists `_listing`.
func _context_seam(method: String, params: Dictionary) -> Variant:
	_params[method] = params
	if method == "context.override":
		return _res({"override": {
			"object_id": params["object_id"], "source_id": "b-harbour", "hidden": params["hidden"],
			"height_m": params["height_m"], "note": params["note"],
		}})
	if method == "context.overrides":
		return _res({"overrides": _listing})
	return _res({})


## The overrides read of a re-import is held until the test releases it, so a second Import can be pressed meanwhile.
func _held_overrides_seam(method: String, _params_unused: Dictionary) -> Variant:
	if method == "context.overrides":
		await _gate.fired
	return _res({"overrides": []})


func _source_seam(method: String, params: Dictionary) -> Variant:
	if method == "source.get":
		var source_id := String(params["source_id"])
		if source_id == "a":
			await _gate.fired
		return _res({"id": source_id, "kind": "buildings", "name": _sources.get(source_id, source_id), "format_id": "geojson",
			"origin": _FILE_OBJECT, "settings": {}})
	if method == "source.changes":
		return _res({"changes": {}})
	if method == "source.list":
		return _res({"sources": _listed})
	return _res({})


func _override(hidden: bool, height: Variant, note: String) -> Dictionary:
	return {"object_id": "b-1", "source_id": "b-harbour", "hidden": hidden, "height_m": height, "note": note}


func _held(hidden: bool, height: Variant, note: String) -> void:
	_listing = [_override(hidden, height, note)]
	await Session.fetch_overrides()


func _make_panel() -> InspectorPanel:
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
	await _settle()
	return panel


func _settle() -> void:
	await get_tree().process_frame
	await get_tree().process_frame


func _make_shell() -> UiShell:
	get_window().size = Vector2i(1600, 900)
	var host := Control.new()
	host.set_anchors_preset(Control.PRESET_TOP_LEFT)
	host.size = Vector2(1600.0, 900.0)
	add_child(host)
	auto_free(host)
	var shell := (load(_SHELL_SCENE) as PackedScene).instantiate() as UiShell
	host.add_child(shell)
	await _settle()
	return shell


# --- the Inspector's hide toggle and Reset height (R1, R2, R3) -----------------------------------------------------------------

func test_hiding_a_building_sends_hidden_true_and_keeps_its_height_and_note() -> void:
	await _held(false, 15.0, "kept from the survey")
	var panel := await _make_panel()
	Session.select_context_object(_BUILDING)
	await _settle()
	var hide := panel.field(&"hide") as CheckBox
	assert_bool(hide.button_pressed).is_false()
	hide.button_pressed = true
	await _settle()
	assert_bool(bool(_params["context.override"]["hidden"])).is_true()
	assert_float(float(_params["context.override"]["height_m"])).is_equal(15.0)
	assert_str(String(_params["context.override"]["note"])).is_equal("kept from the survey")


func test_reset_height_keeps_a_hidden_building_hidden_and_its_note() -> void:
	await _held(true, 15.0, "kept from the survey")
	var panel := await _make_panel()
	Session.select_context_object(_BUILDING)
	await _settle()
	var reset := panel.field(&"reset_height") as Button
	assert_str(reset.text).is_equal("Reset height")
	reset.pressed.emit()
	await _settle()
	assert_bool(bool(_params["context.override"]["hidden"])).is_true()
	assert_object(_params["context.override"]["height_m"]).is_null()
	assert_str(String(_params["context.override"]["note"])).is_equal("kept from the survey")


## T-162: the card's buttons take the keyboard focus, so Tab reaches them in the Inspector.
func test_the_card_shows_the_users_note_and_its_buttons_are_reachable_by_tab() -> void:
	await _held(false, 15.0, "kept from the survey")
	var panel := await _make_panel()
	Session.select_context_object(_BUILDING)
	await _settle()
	var note := panel.field(&"note") as Label
	assert_str(note.text).is_equal("kept from the survey")
	assert_int((panel.field(&"override_height") as Button).focus_mode).is_equal(Control.FOCUS_ALL)
	assert_int((panel.field(&"reset_height") as Button).focus_mode).is_equal(Control.FOCUS_ALL)


# --- Show again clears the hidden flag and keeps the rest (R12) -----------------------------------------------------------------

func test_show_again_clears_hidden_and_keeps_the_height_and_note() -> void:
	await _held(true, 15.0, "kept from the survey")
	var shell := await _make_shell()
	var hidden := shell.get("_hidden_dialog") as HiddenObjectsDialog
	hidden.show_for("Harbour blocks", Session.overrides_of_source("b-harbour"))
	hidden.show_again_button(0).pressed.emit()
	await _settle()
	assert_bool(bool(_params["context.override"]["hidden"])).is_false()
	assert_float(float(_params["context.override"]["height_m"])).is_equal(15.0)
	assert_str(String(_params["context.override"]["note"])).is_equal("kept from the survey")


# --- a refreshed listing drops what it no longer has (R4) -----------------------------------------------------------------

func test_a_refreshed_listing_drops_the_overrides_it_no_longer_has() -> void:
	await _held(true, null, "")
	assert_dict(Session.override_of("b-1")).is_not_empty()
	_listing = []
	await Session.fetch_overrides("b-harbour")
	assert_dict(Session.override_of("b-1")).is_empty()


# --- a re-import with no change shows no report (R11) ---------------------------------------------------------------------

func test_a_re_import_with_no_change_shows_the_status_line_and_no_report() -> void:
	var shell := await _make_shell()
	var report := shell.get("_change_report") as ChangeReportDialog
	await shell._on_reimported({"name": "Harbour blocks", "changes": _NO_CHANGES}, [])
	assert_bool(report.visible).is_false()
	assert_str(_status[_status.size() - 1]).is_equal("'%s' re-imported: no changes." % "Harbour blocks")


# --- a stale Layers menu read is dropped (P2b) ----------------------------------------------------------------------------

func test_a_stale_menu_read_is_dropped_and_the_menu_acts_on_the_source_it_lists() -> void:
	_sources = {"a": "Alpha blocks", "b": "Beta blocks"}
	var source_a := {"id": "a", "kind": "buildings", "name": "Alpha blocks", "format_id": "geojson", "object_count": 1,
		"imported_at": "2026-12-01", "attribution": "", "licence": "", "surface_model": false, "available": true, "shown": true,
		"resolution_m": null, "read_only": []}
	var source_b := source_a.duplicate()
	source_b["id"] = "b"
	source_b["name"] = "Beta blocks"
	_listed = [source_a, source_b]
	Session.fetch_sources()
	await _settle()
	var panel := LayersPanel.new()
	add_child(panel)
	auto_free(panel)
	await _settle()
	panel.open_context_menu(panel.row(LayersPanel.ROW_SOURCE, "a"), Vector2(20.0, 20.0))
	panel.open_context_menu(panel.row(LayersPanel.ROW_SOURCE, "b"), Vector2(20.0, 20.0))
	await _settle()
	_gate.fired.emit()
	await _settle()
	assert_str(String(panel.get("_menu_source_id"))).is_equal("b")
	var menu := panel.context_menu()
	var reimport := -1
	for index in menu.item_count:
		if menu.get_item_text(index) == "Re-import…":
			reimport = menu.get_item_id(index)
	assert_int(reimport).is_not_equal(-1)
	var asked: Array = []
	panel.reimport_requested.connect(func(source_id: String) -> void: asked.append(source_id))
	menu.id_pressed.emit(reimport)
	assert_array(asked).is_equal(["b"])
	menu.hide()


# --- a second Import while the overrides are read sends no second run (D4) ------------------------------------------------

func test_a_second_import_while_the_overrides_are_read_sends_no_second_run() -> void:
	Session.set_context_request_override(_held_overrides_seam)
	var dialog := ImportDialog.new()
	add_child(dialog)
	auto_free(dialog)
	dialog.requester = func(method: String, _params_unused: Dictionary) -> IpcEnvelope:
		if method == "import.run":
			_runs.append(method)
		return _err("not needed here")
	dialog.set("_reimport_of", "src-1")
	dialog._run_import()
	dialog._run_import()
	assert_bool(dialog.is_busy()).is_true()
	assert_bool(dialog.get_ok_button().disabled).is_true()
	_gate.fired.emit()
	await _settle()
	assert_int(_runs.size()).is_equal(1)


# --- the locked re-import names its source, says Re-import, locks Import as, and refuses a second one (D9) ---------------

func test_a_locked_re_import_names_its_source_and_locks_import_as() -> void:
	var dialog := ImportDialog.new()
	add_child(dialog)
	auto_free(dialog)
	dialog.set("_reimport_locked", true)
	dialog.set("_reimport_name", "Harbour blocks")
	dialog.call("_refresh_reimport_state")
	dialog.call("_enter_step", ImportDialog.STEP_SETTINGS)
	assert_str(dialog.title).is_equal("Re-import “Harbour blocks”")
	assert_str(dialog.get_ok_button().text).is_equal("Re-import")
	assert_bool((dialog.get("_import_as") as OptionButton).disabled).is_true()
	assert_bool((dialog.get("_settings_reimport_note") as Label).visible).is_true()
	dialog.call("_unlock_reimport")
	assert_str(dialog.title).is_equal("Import data")
	assert_bool((dialog.get("_import_as") as OptionButton).disabled).is_false()


func test_a_re_import_asked_while_a_run_is_in_flight_is_refused() -> void:
	var dialog := ImportDialog.new()
	add_child(dialog)
	auto_free(dialog)
	dialog.set("_import_running", true)
	await dialog.begin_reimport("src-1", [] as Array[Dictionary])
	assert_str(String(dialog.get("_reimport_pending"))).is_equal("")
	assert_bool(bool(dialog.get("_reimport_locked"))).is_false()


# --- Import is disabled for the whole run, and a locked file re-import offers files only (fix round 2) -------------------------

## A re-import's run reads the overrides first, while the dialog still shows the Settings step. Settings with a coordinate system give that
## step no reason against Import, so only the running flag can disable it: the held read shows that it does (fix round 2, F8b).
func test_import_is_disabled_while_a_run_is_in_flight_before_it_reaches_the_import_step() -> void:
	Session.set_context_request_override(_held_overrides_seam)
	var dialog := ImportDialog.new()
	add_child(dialog)
	auto_free(dialog)
	dialog.requester = func(method: String, _params_unused: Dictionary) -> IpcEnvelope:
		if method == "import.run":
			_runs.append(method)
		return _err("not needed here")
	dialog.set("_reimport_of", "src-1")
	dialog.set("_settings", {"horizontal_crs": "EPSG:5514"})
	dialog.call("_enter_step", ImportDialog.STEP_SETTINGS)
	for field_name: String in ["_unit", "_max_total", "_near_band"]:
		(dialog.get(field_name) as NumberField).set_value(1.0)
	(dialog.get("_tree_spacing") as NumberField).set_value(10.0)
	dialog.call("_refresh_buttons")
	assert_str(dialog.reason_for_step(ImportDialog.STEP_SETTINGS)).is_empty()
	assert_bool(dialog.get_ok_button().disabled).is_false()
	dialog.call("_run_import")
	await _settle()
	assert_int(int(dialog.get("_step"))).is_equal(ImportDialog.STEP_SETTINGS)
	assert_bool(dialog.is_busy()).is_true()
	assert_bool(dialog.get_ok_button().disabled).is_true()
	_gate.fired.emit()
	await _settle()


func test_a_locked_file_re_import_offers_files_only_and_says_so() -> void:
	var dialog := ImportDialog.new()
	add_child(dialog)
	auto_free(dialog)
	var online := dialog.get("_online") as Button
	var intro := dialog.get("_source_intro") as Label
	var import_as_note := dialog.get("_import_as_note") as Label
	dialog.set("_reimport_locked", true)
	dialog.set("_reimport_name", "Harbour blocks")
	dialog.call("_refresh_reimport_state")
	assert_bool(online.visible).is_false()
	assert_str(intro.text).is_equal("Choose the files that refresh this source. They keep its kind and format, such as the sheets of one survey.")
	assert_str(import_as_note.text).is_equal("A re-import keeps the kind of its source, so Import as cannot change it.")
	dialog.call("_unlock_reimport")
	assert_bool(online.visible).is_true()
	assert_str(intro.text).is_equal("Choose files to import, or an online source. Several files of one format, such as the sheets of one survey, form one source.")
	assert_str(import_as_note.text).is_equal("Detect reads the files and finds their kind. Choose a kind only when that is wrong.")

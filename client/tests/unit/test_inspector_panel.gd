extends GdUnitTestSuite
## The Inspector panel (T-143): its subjects and rows, the read-only fields, the name and attribution edits (Enter, Esc, focus loss,
## the held reply, the refused reply), the check boxes, the Details (the detail's rows, the cache, the error), the removal, the refresh
## and the focus. The panel runs against a scripted source seam ([method Session.set_source_request_override]). Every click and key
## goes through Input.parse_input_event (T-143 amendment 3). The one signal emitted by hand is the removal dialog's `confirmed`, which
## the test emits in place of its OK button, so the dialog's own handler runs; the cancel and the remove paths reach the dialog by input.

const _SHELL_SCENE := "res://addons/coypu_shell/ui/shell/ui_shell.tscn"
const _THEME := "res://addons/coypu_shell/ui/theme/engineering_theme.tres"
const _SANDBOX_THEME := "res://addons/coypu_shell/ui/theme/sandbox_theme.tres"
const _ALIGNMENT_1 := {"alignment_id": "al-1", "name": "Kralupy line", "mode": "heavy_rail", "station_start": 0.0,
	"station_end": 18184.97, "length": 18184.97, "warnings": [], "profile_idealised": false}
const _ALIGNMENT_2 := {"alignment_id": "al-2", "name": "", "mode": "light_rail_tram", "station_start": 0.0,
	"station_end": 500.0, "length": 500.0, "warnings": ["Synthetic warning"], "profile_idealised": false}
const _NAME_ERROR := "A name needs 1 to 120 characters, with no line breaks or control characters."
const _ATTRIBUTION_ERROR := "An attribution is at most 500 characters, with no line breaks or control characters."
const _LICENCE_ERROR := "A licence is at most 120 characters, with no line breaks or control characters."
const _DETAILS_CLOSED := "More properties"
const _DETAILS_OPEN := "Fewer properties"

## The seam's answers by method (a function reference, a held reply, or an envelope); the methods asked, in order; the last params.
var _replies: Dictionary = {}
var _requests := PackedStringArray()
var _params: Dictionary = {}
var _statuses := PackedStringArray()
var _gate := [false]
var _held_reply: IpcEnvelope
var _removed := PackedStringArray()
var _window_size := Vector2i.ZERO
var _shell: UiShell = null


## A playback that records the transport calls, as the timeline tests' spy does.
class SpyTransport extends PlaybackController:
	var calls := PackedStringArray()

	func is_bound() -> bool:
		return true

	func duration() -> float:
		return 4.0

	func toggle() -> void:
		calls.append("toggle")


func before_test() -> void:
	_replies = {}
	_requests = PackedStringArray()
	_params = {}
	_statuses = PackedStringArray()
	_gate = [false]
	_removed = PackedStringArray()
	_window_size = get_window().size
	Session.set_source_request_override(_seam)
	EventBus.status_message.connect(_record_status)


func after_test() -> void:
	EventBus.status_message.disconnect(_record_status)
	# A reply still held by a test is released, so its coroutine ends with the test.
	_gate[0] = true
	if is_instance_valid(_shell):
		_shell.close_dialogs()
	_shell = null
	get_window().size = _window_size
	Session.selection().clear()
	_replies = {"source.list": _res({"sources": []})}
	Session.fetch_sources()
	Session.set_source_request_override(Callable())
	Session.replace_project({"project_id": "", "crs": null, "base_point": null, "alignments": []}, PackedStringArray())
	Session.set_import_coypu_result({})


func _record_status(text: String) -> void:
	_statuses.append(text)


func _seam(method: String, params: Dictionary) -> Variant:
	_requests.append(method)
	_params[method] = params
	var reply: Variant = _replies.get(method, _err("E_TEST", "no reply scripted for %s" % method))
	if reply is Callable:
		return await (reply as Callable).call(params)
	return reply


## Answers with `_held_reply` once the test sets `_gate[0]`: a reply that is still in flight.
func _held(_params_unused: Dictionary) -> IpcEnvelope:
	while not _gate[0]:
		await get_tree().process_frame
	return _held_reply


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


func _count(method: String) -> int:
	var total := 0
	for asked: String in _requests:
		if asked == method:
			total += 1
	return total


func _source(source_id: String, kind: String, source_name: String, extra: Dictionary = {}) -> Dictionary:
	var source := {
		"id": source_id, "kind": kind, "name": source_name, "format_id": "test", "object_count": 1,
		"imported_at": "2026-12-03T10:15:00+00:00", "attribution": "Synthetic survey", "licence": "CC BY 4.0",
		"surface_model": false, "available": true, "shown": true, "resolution_m": 1.0, "read_only": [],
	}
	source.merge(extra, true)
	return source


## The fixture: a terrain file (all three fields editable), a provider's terrain (read-only), and an imagery file.
func _fixture_sources() -> Array:
	return [
		_source("t-file", "terrain", "Synthetic cutting"),
		_source("t-provider", "terrain", "Synthetic provider", {
			"format_id": "provider", "attribution": "Synthetic provider", "licence": "Synthetic licence",
			"surface_model": true, "resolution_m": 30.0, "read_only": ["attribution", "licence", "surface_model"],
		}),
		_source("i-file", "imagery", "Synthetic orthophoto", {"resolution_m": null, "read_only": ["surface_model"]}),
	]


func _seed_project(alignment_count: int = 2, run_count: int = 2) -> void:
	var alignments: Array = [_ALIGNMENT_1, _ALIGNMENT_2]
	Session.replace_project({
		"project_id": "p-synthetic", "crs": "EPSG:5514", "name": "Synthetic project",
		"base_point": {"easting": 1.0, "northing": 2.0, "height": 3.0}, "path": null, "dirty": false,
		"alignments": alignments.slice(0, alignment_count),
	}, PackedStringArray(["Synthetic warning"]))
	var runs: Array = []
	for index in run_count:
		runs.append({"run_id": "r-%d" % index})
	Session.set_import_coypu_result({"alignments": alignments.slice(0, alignment_count), "runs": runs})


func _seed_sources() -> void:
	_replies["source.list"] = _res({"sources": _fixture_sources()})
	Session.fetch_sources()


func _seed() -> void:
	_seed_project()
	_seed_sources()


## The reply to `alignment.update`: the alignment as the request left it.
func _updated_alignment(params: Dictionary) -> IpcEnvelope:
	var base: Dictionary = _ALIGNMENT_1 if String(params.get("alignment_id", "")) == "al-1" else _ALIGNMENT_2
	var summary := base.duplicate()
	for key: String in ["name", "profile_idealised"]:
		if params.has(key):
			summary[key] = params[key]
	return _res(summary)


## The reply to `source.update`: the source as the request left it, for the fields the request names.
func _updated_source(params: Dictionary) -> IpcEnvelope:
	var summary := _source(String(params.get("source_id", "")), "terrain", "Synthetic cutting")
	for key: String in ["name", "attribution", "licence", "surface_model"]:
		if params.has(key):
			summary[key] = params[key]
	return _res(summary)


func _detail_file() -> Dictionary:
	return {
		"id": "t-file", "kind": "terrain", "name": "Synthetic cutting", "format_id": "test",
		"origin": {"type": "file", "paths": ["/projects/in/synthetic_cutting.xml"], "sha256": ["0"]},
		"settings": {
			"horizontal_crs": null, "vertical_crs": null, "coordinate_order": "auto", "linear_unit_m": 1.0,
			"clip": {"type": "corridor", "buffer_m": 250.0, "alignment_ids": [], "station_from": null, "station_to": null},
			"point_classes": [2, 7], "display_resolution_m": null, "nodata": null, "surface_model": false,
		},
		"declared_crs": "EPSG:5514", "effective_crs": "EPSG:5514", "transformation": "none",
		"transformation_accuracy_m": 0.5, "licence": "CC BY 4.0", "attribution": "Synthetic survey",
		"imported_at": "2026-12-03T10:15:00+00:00", "tool_version": "0.1.0",
		"objects": [{"key": "a", "id": "a", "content_hash": "h"}], "warnings": ["Synthetic warning"], "resolution_m": 1.0,
	}


func _detail_provider() -> Dictionary:
	var detail := _detail_file()
	detail["id"] = "t-provider"
	detail["origin"] = {"type": "provider", "provider_id": "cuzk-dmr5g", "query": "{\"resolution\":1}", "sha256": []}
	detail["resolution_m"] = 30.0
	return detail


# --- helpers: real input (T-143 amendment 3) --------------------------------------------------------------------------

func _settle() -> void:
	await get_tree().process_frame
	await get_tree().process_frame


## A panel in a host, sized as a dock slot; the window is made large enough for the real clicks (restored after the test).
func _make_panel(size: Vector2 = Vector2(320.0, 900.0)) -> InspectorPanel:
	get_window().size = Vector2i(size)
	var host := Control.new()
	host.theme = load(_THEME) as Theme
	host.set_anchors_preset(Control.PRESET_TOP_LEFT)
	host.size = size
	add_child(host)
	auto_free(host)
	var panel := InspectorPanel.new()
	host.add_child(panel)
	panel.position = Vector2.ZERO
	panel.size = size
	await _settle()
	return panel


## The shell in a host, filling the window, as the layers tests make it.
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


## Presses and releases `button` at `at`: the pointer is warped there, two frames pass, then the motion, press and release go through
## Input.parse_input_event. The panel's Tree-free controls take the same path as a user's click.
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


func _click(control: Control) -> void:
	await _click_at(control.get_global_rect().get_center())


func _key(keycode: Key, pressed: bool = true) -> InputEventKey:
	var event := InputEventKey.new()
	event.keycode = keycode
	event.physical_keycode = keycode
	event.pressed = pressed
	return event


## Sends one key press and its release through Input.parse_input_event, as the keyboard does.
func _send_key(keycode: Key) -> void:
	Input.parse_input_event(_key(keycode))
	await get_tree().process_frame
	Input.parse_input_event(_key(keycode, false))
	await _settle()


## Types `text`, one character per key press, through Input.parse_input_event (a text character carries its unicode).
func _type_text(text: String) -> void:
	for index in text.length():
		var code := text.unicode_at(index)
		var press := InputEventKey.new()
		press.unicode = code
		press.pressed = true
		Input.parse_input_event(press)
		await get_tree().process_frame
		var release := InputEventKey.new()
		release.unicode = code
		release.pressed = false
		Input.parse_input_event(release)
		await get_tree().process_frame
	await _settle()


## Clears a text field by moving to its end and pressing Backspace for each character it holds.
func _clear_field(edit: LineEdit) -> void:
	await _send_key(KEY_END)
	var count := edit.text.length()
	for _index in count:
		await _send_key(KEY_BACKSPACE)


func _label_text(panel: InspectorPanel, key: StringName) -> String:
	return (panel.field(key) as Label).text


func _line_text(panel: InspectorPanel, key: StringName) -> String:
	return (panel.field(key) as LineEdit).text


# --- the subjects (AC 1) ----------------------------------------------------------------------------------------------

func test_with_nothing_selected_the_panel_shows_the_project_rows() -> void:
	_seed()
	var panel := await _make_panel()
	assert_str(String(panel.subject())).is_equal("project")
	assert_str(panel.heading().text).is_equal("Project")
	assert_str(_label_text(panel, &"name")).is_equal("Synthetic project")
	assert_str(_label_text(panel, &"file")).is_equal("Not saved yet")
	assert_str(_label_text(panel, &"crs")).is_equal("EPSG:5514")
	assert_str(_label_text(panel, &"base_point")).is_equal("E 1.000 · N 2.000 · H 3.000")
	assert_str(_label_text(panel, &"contents")).is_equal("2 alignments · 2 runs · 3 sources")
	assert_str(_label_text(panel, &"warnings")).is_equal("Synthetic warning")


func test_the_project_contents_are_singular_and_plural_right() -> void:
	_seed_project(1, 1)
	_seed_sources()
	var panel := await _make_panel()
	assert_str(_label_text(panel, &"contents")).is_equal("1 alignment · 1 run · 3 sources")
	_replies["source.list"] = _res({"sources": [_fixture_sources()[0]]})
	await Session.fetch_sources()
	await _settle()
	assert_str(_label_text(panel, &"contents")).is_equal("1 alignment · 1 run · 1 source")


func test_a_saved_project_shows_its_file_name_and_the_full_path_as_the_tooltip() -> void:
	_seed_project()
	Session.replace_project({"project_id": "p-synthetic", "crs": null, "base_point": null, "name": "Saved",
		"path": "/projects/saved_synthetic.coypu", "dirty": false, "alignments": []}, PackedStringArray())
	var panel := await _make_panel()
	assert_str(_label_text(panel, &"file")).is_equal("saved_synthetic.coypu")
	assert_str(panel.field(&"file").tooltip_text).is_equal("/projects/saved_synthetic.coypu")
	assert_str(_label_text(panel, &"crs")).is_equal("Not set")
	assert_str(_label_text(panel, &"base_point")).is_equal("Not set")
	assert_object(panel.field(&"warnings")).is_null()


func test_selecting_an_alignment_shows_its_rows() -> void:
	_seed()
	var panel := await _make_panel()
	Session.selection().select(SelectionState.KIND_ALIGNMENT, "al-1")
	await _settle()
	assert_str(String(panel.subject())).is_equal("alignment")
	assert_str(panel.subject_id()).is_equal("al-1")
	assert_str(_line_text(panel, &"name")).is_equal("Kralupy line")
	assert_str(_label_text(panel, &"mode")).is_equal("Heavy rail")
	assert_str(_label_text(panel, &"stations")).is_equal("km\u00a00.000 – km\u00a018.185")
	assert_str(_label_text(panel, &"length")).is_equal("18184.97")
	var idealised := panel.field(&"profile_idealised") as CheckBox
	assert_bool(idealised.button_pressed).is_false()
	assert_str(idealised.text).is_equal("Vertical profile is idealised")
	assert_object(panel.field(&"warnings")).is_null()
	# The unnamed second alignment has an empty name and a warning.
	Session.selection().select(SelectionState.KIND_ALIGNMENT, "al-2")
	await _settle()
	assert_str(_line_text(panel, &"name")).is_equal("")
	assert_str(_label_text(panel, &"warnings")).is_equal("Synthetic warning")
	assert_str(_label_text(panel, &"mode")).is_equal("Tram")


func test_a_source_shows_its_rows_and_the_heading_names_its_kind() -> void:
	_seed()
	var panel := await _make_panel()
	Session.selection().select(SelectionState.KIND_SOURCE, "t-file")
	await _settle()
	assert_str(panel.heading().text).is_equal("Terrain source")
	assert_str(_label_text(panel, &"kind")).is_equal("Terrain · test")
	assert_object(panel.field(&"state")).is_null()
	assert_str(_line_text(panel, &"name")).is_equal("Synthetic cutting")
	assert_str(_line_text(panel, &"attribution")).is_equal("Synthetic survey")
	assert_str(_line_text(panel, &"licence")).is_equal("CC BY 4.0")
	assert_bool((panel.field(&"surface_model") as CheckBox).button_pressed).is_false()
	assert_str(_label_text(panel, &"imported")).is_equal("2026-12-03 10:15 UTC")
	assert_object(panel.remove_button()).is_not_null()
	Session.selection().select(SelectionState.KIND_SOURCE, "i-file")
	await _settle()
	assert_str(panel.heading().text).is_equal("Imagery source")
	Session.selection().select(SelectionState.KIND_SOURCE, "t-file")
	await _settle()


func test_a_hidden_or_unavailable_source_shows_its_state() -> void:
	_seed()
	_replies["source.list"] = _res({"sources": [_source("t-file", "terrain", "Synthetic cutting",
		{"shown": false, "available": false})]})
	Session.fetch_sources()
	var panel := await _make_panel()
	Session.selection().select(SelectionState.KIND_SOURCE, "t-file")
	await _settle()
	assert_str(_label_text(panel, &"state")).is_equal("Hidden in the view\nUnavailable")


func test_clearing_the_selection_returns_to_the_project() -> void:
	_seed()
	var panel := await _make_panel()
	Session.selection().select(SelectionState.KIND_ALIGNMENT, "al-1")
	await _settle()
	Session.selection().clear()
	await _settle()
	assert_str(String(panel.subject())).is_equal("project")
	assert_str(panel.heading().text).is_equal("Project")
	assert_object(panel.field(&"stations")).is_null()


# --- the read-only fields (AC 2) --------------------------------------------------------------------------------------

func test_a_provider_source_shows_its_three_fields_as_labels_with_the_note() -> void:
	_seed()
	var panel := await _make_panel()
	Session.selection().select(SelectionState.KIND_SOURCE, "t-provider")
	await _settle()
	assert_bool(panel.field(&"attribution") is Label).is_true()
	assert_bool(panel.field(&"licence") is Label).is_true()
	assert_bool(panel.field(&"surface_model") is Label).is_true()
	assert_str(_label_text(panel, &"attribution")).is_equal("Synthetic provider")
	assert_str(_label_text(panel, &"surface_model")).is_equal("Surface model")
	assert_str(_label_text(panel, &"read_only_note")).is_equal(
		"Set by the data provider: attribution, licence, surface model.")
	assert_str(_label_text(panel, &"kind")).is_equal("Terrain · provider")


func test_an_imagery_file_source_has_no_surface_model_row() -> void:
	_seed()
	var panel := await _make_panel()
	Session.selection().select(SelectionState.KIND_SOURCE, "i-file")
	await _settle()
	assert_object(panel.field(&"surface_model")).is_null()
	assert_bool(panel.field(&"attribution") is LineEdit).is_true()
	assert_bool(panel.field(&"licence") is LineEdit).is_true()
	assert_object(panel.field(&"read_only_note")).is_null()


func test_a_terrain_file_source_has_all_three_fields_editable() -> void:
	_seed()
	var panel := await _make_panel()
	Session.selection().select(SelectionState.KIND_SOURCE, "t-file")
	await _settle()
	assert_bool(panel.field(&"attribution") is LineEdit).is_true()
	assert_bool(panel.field(&"licence") is LineEdit).is_true()
	assert_bool(panel.field(&"surface_model") is CheckBox).is_true()
	assert_bool((panel.field(&"attribution") as LineEdit).editable).is_true()
	assert_object(panel.field(&"read_only_note")).is_null()


# --- the name edits (AC 3) ----------------------------------------------------------------------------------------------

func test_enter_sends_alignment_update_once_with_the_stripped_name() -> void:
	_seed()
	_replies["alignment.update"] = Callable(self, "_updated_alignment")
	var panel := await _make_panel()
	Session.selection().select(SelectionState.KIND_ALIGNMENT, "al-1")
	await _settle()
	var edit := panel.field(&"name") as LineEdit
	await _click(edit)
	await _clear_field(edit)
	await _type_text("  Renamed line  ")
	await _send_key(KEY_ENTER)
	assert_int(_count("alignment.update")).is_equal(1)
	assert_str(String(_params["alignment.update"]["name"])).is_equal("Renamed line")
	assert_str(String(_params["alignment.update"]["alignment_id"])).is_equal("al-1")
	assert_str((Session.alignments()[0] as Dictionary)["name"]).is_equal("Renamed line")
	# The reply rebuilt the row, so the field is a new control: the old one is freed.
	assert_bool((panel.field(&"name") as LineEdit).has_focus()).is_false()


func test_an_unchanged_name_sends_nothing() -> void:
	_seed()
	_replies["alignment.update"] = Callable(self, "_updated_alignment")
	var panel := await _make_panel()
	Session.selection().select(SelectionState.KIND_ALIGNMENT, "al-1")
	await _settle()
	var edit := panel.field(&"name") as LineEdit
	await _click(edit)
	await _send_key(KEY_ENTER)
	assert_int(_count("alignment.update")).is_equal(0)
	assert_bool(edit.has_focus()).is_false()
	assert_object(panel.error_label(&"name")).is_not_null()
	assert_bool(panel.error_label(&"name").visible).is_false()


func test_an_invalid_name_sends_nothing_keeps_the_focus_and_shows_the_error() -> void:
	_seed()
	_replies["alignment.update"] = Callable(self, "_updated_alignment")
	var panel := await _make_panel()
	Session.selection().select(SelectionState.KIND_ALIGNMENT, "al-1")
	await _settle()
	var edit := panel.field(&"name") as LineEdit
	var cases := ["", "x".repeat(121), "line one\nline two", "a" + String.chr(0x202E) + "b"]
	for text: String in cases:
		await _click(edit)
		edit.text = text
		await _send_key(KEY_ENTER)
		assert_int(_count("alignment.update")).append_failure_message("sent %s" % text).is_equal(0)
		assert_bool(edit.has_focus()).append_failure_message("focus lost on %s" % text).is_true()
		assert_str(edit.text).is_equal(text)
		assert_bool(panel.error_label(&"name").visible).is_true()
		assert_str(panel.error_label(&"name").text).is_equal(_NAME_ERROR)
		edit.release_focus()
		await _settle()
	var long_attribution := await _attribution_refusal(panel)
	assert_str(long_attribution).is_equal(_ATTRIBUTION_ERROR)


## An attribution of 501 characters is refused on Enter; returns the error shown for it.
func _attribution_refusal(panel: InspectorPanel) -> String:
	Session.selection().select(SelectionState.KIND_SOURCE, "t-file")
	await _settle()
	var edit := panel.field(&"attribution") as LineEdit
	await _click(edit)
	edit.text = "y".repeat(501)
	await _send_key(KEY_ENTER)
	assert_int(_count("source.update")).is_equal(0)
	var shown := panel.error_label(&"attribution").text
	edit.release_focus()
	await _settle()
	return shown


func test_a_licence_of_121_characters_is_refused_client_side() -> void:
	_seed()
	var panel := await _make_panel()
	Session.selection().select(SelectionState.KIND_SOURCE, "t-file")
	await _settle()
	var edit := panel.field(&"licence") as LineEdit
	await _click(edit)
	edit.text = "l".repeat(121)
	await _send_key(KEY_ENTER)
	assert_int(_count("source.update")).is_equal(0)
	assert_str(panel.error_label(&"licence").text).is_equal(_LICENCE_ERROR)
	edit.release_focus()
	await _settle()


func test_escape_restores_the_stored_value_clears_the_error_and_releases_the_focus() -> void:
	_seed()
	_replies["alignment.update"] = Callable(self, "_updated_alignment")
	var panel := await _make_panel()
	Session.selection().select(SelectionState.KIND_ALIGNMENT, "al-1")
	await _settle()
	var edit := panel.field(&"name") as LineEdit
	await _click(edit)
	await _clear_field(edit)
	await _type_text("Abandoned")
	await _send_key(KEY_ESCAPE)
	assert_str(edit.text).is_equal("Kralupy line")
	assert_bool(edit.has_focus()).is_false()
	assert_int(_count("alignment.update")).is_equal(0)
	assert_bool(panel.error_label(&"name").visible).is_false()


func test_escape_clears_a_refused_name_and_restores_it() -> void:
	_seed()
	var panel := await _make_panel()
	Session.selection().select(SelectionState.KIND_ALIGNMENT, "al-1")
	await _settle()
	var edit := panel.field(&"name") as LineEdit
	await _click(edit)
	edit.text = ""
	await _send_key(KEY_ENTER)
	assert_bool(panel.error_label(&"name").visible).is_true()
	await _send_key(KEY_ESCAPE)
	assert_str(edit.text).is_equal("Kralupy line")
	assert_bool(panel.error_label(&"name").visible).is_false()
	assert_bool(edit.has_focus()).is_false()


func test_losing_the_focus_commits_a_valid_name() -> void:
	_seed()
	_replies["alignment.update"] = Callable(self, "_updated_alignment")
	var panel := await _make_panel()
	Session.selection().select(SelectionState.KIND_ALIGNMENT, "al-1")
	await _settle()
	var edit := panel.field(&"name") as LineEdit
	await _click(edit)
	await _clear_field(edit)
	await _type_text("Focus loss name")
	edit.release_focus()
	await _settle()
	assert_int(_count("alignment.update")).is_equal(1)
	assert_str(String(_params["alignment.update"]["name"])).is_equal("Focus loss name")


func test_losing_the_focus_on_an_invalid_name_restores_it_and_keeps_the_reason() -> void:
	_seed()
	var panel := await _make_panel()
	Session.selection().select(SelectionState.KIND_ALIGNMENT, "al-1")
	await _settle()
	var edit := panel.field(&"name") as LineEdit
	await _click(edit)
	await _clear_field(edit)
	edit.release_focus()
	await _settle()
	assert_int(_count("alignment.update")).is_equal(0)
	assert_str(edit.text).is_equal("Kralupy line")
	assert_str(panel.error_label(&"name").text).is_equal(_NAME_ERROR)
	assert_bool(panel.error_label(&"name").visible).is_true()


func test_a_held_reply_keeps_the_field_uneditable_and_pending_until_it_is_released() -> void:
	_seed()
	_held_reply = _res(_updated_alignment({"alignment_id": "al-1", "name": "Held name"}).result)
	_replies["alignment.update"] = Callable(self, "_held")
	var panel := await _make_panel()
	Session.selection().select(SelectionState.KIND_ALIGNMENT, "al-1")
	await _settle()
	var edit := panel.field(&"name") as LineEdit
	await _click(edit)
	await _clear_field(edit)
	await _type_text("Held name")
	await _send_key(KEY_ENTER)
	await _settle()
	assert_bool(panel.is_pending(&"name")).is_true()
	assert_bool(edit.editable).is_false()
	_gate[0] = true
	await _settle()
	assert_bool(panel.is_pending(&"name")).is_false()
	assert_str(_line_text(panel, &"name")).is_equal("Held name")


func test_a_pending_edit_is_not_sent_again_when_the_focus_comes_and_goes() -> void:
	_seed()
	_held_reply = _res(_updated_alignment({"alignment_id": "al-1", "name": "Held name"}).result)
	_replies["alignment.update"] = Callable(self, "_held")
	var panel := await _make_panel()
	Session.selection().select(SelectionState.KIND_ALIGNMENT, "al-1")
	await _settle()
	var edit := panel.field(&"name") as LineEdit
	await _click(edit)
	await _clear_field(edit)
	await _type_text("Held name")
	await _send_key(KEY_ENTER)
	assert_bool(panel.is_pending(&"name")).is_true()
	# The field takes the focus again and gives it up while the reply is in flight: the edit is not sent a second time.
	(panel.field(&"name") as LineEdit).grab_focus()
	await _settle()
	(panel.field(&"name") as LineEdit).release_focus()
	await _settle()
	assert_int(_count("alignment.update")).is_equal(1)
	_gate[0] = true
	await _settle()
	assert_bool(panel.is_pending(&"name")).is_false()


func test_an_err_reply_restores_the_stored_value_and_gives_the_backend_message() -> void:
	_seed()
	_replies["alignment.update"] = _err("E_BAD_PARAMS", "Synthetic refusal")
	var panel := await _make_panel()
	Session.selection().select(SelectionState.KIND_ALIGNMENT, "al-1")
	await _settle()
	var edit := panel.field(&"name") as LineEdit
	await _click(edit)
	await _clear_field(edit)
	await _type_text("Refused name")
	await _send_key(KEY_ENTER)
	await _settle()
	assert_str(_line_text(panel, &"name")).is_equal("Kralupy line")
	assert_bool((panel.field(&"name") as LineEdit).editable).is_true()
	assert_bool(panel.is_pending(&"name")).is_false()
	assert_array(Array(_statuses)).contains(["Synthetic refusal"])
	assert_str((Session.alignments()[0] as Dictionary)["name"]).is_equal("Kralupy line")


func test_source_name_attribution_and_licence_go_through_source_update() -> void:
	_seed()
	_replies["source.update"] = Callable(self, "_updated_source")
	var panel := await _make_panel()
	Session.selection().select(SelectionState.KIND_SOURCE, "t-file")
	await _settle()
	var name_edit := panel.field(&"name") as LineEdit
	await _click(name_edit)
	await _clear_field(name_edit)
	await _type_text("Renamed cutting")
	await _send_key(KEY_ENTER)
	assert_str(String(_params["source.update"]["name"])).is_equal("Renamed cutting")
	assert_str(String(_params["source.update"]["source_id"])).is_equal("t-file")
	var attribution := panel.field(&"attribution") as LineEdit
	await _click(attribution)
	await _clear_field(attribution)
	await _type_text("New attribution")
	await _send_key(KEY_ENTER)
	assert_str(String(_params["source.update"]["attribution"])).is_equal("New attribution")
	var licence := panel.field(&"licence") as LineEdit
	await _click(licence)
	await _clear_field(licence)
	await _type_text("CC0")
	await _send_key(KEY_ENTER)
	assert_str(String(_params["source.update"]["licence"])).is_equal("CC0")
	assert_int(_count("source.update")).is_equal(3)


# --- the check boxes (AC 4) ---------------------------------------------------------------------------------------------

func test_toggling_profile_idealised_sends_alignment_update_and_the_profile_note_follows() -> void:
	_seed()
	_replies["alignment.update"] = Callable(self, "_updated_alignment")
	var panel := await _make_panel()
	Session.selection().select(SelectionState.KIND_ALIGNMENT, "al-1")
	await _settle()
	assert_bool(ProfilePanel.is_idealised(Session.alignments(), "al-1")).is_false()
	await _click(panel.field(&"profile_idealised"))
	assert_int(_count("alignment.update")).is_equal(1)
	assert_bool(bool(_params["alignment.update"]["profile_idealised"])).is_true()
	assert_bool(ProfilePanel.is_idealised(Session.alignments(), "al-1")).is_true()
	assert_bool((panel.field(&"profile_idealised") as CheckBox).button_pressed).is_true()


func test_toggling_surface_model_sends_source_update() -> void:
	_seed()
	_replies["source.update"] = Callable(self, "_updated_source")
	var panel := await _make_panel()
	Session.selection().select(SelectionState.KIND_SOURCE, "t-file")
	await _settle()
	await _click(panel.field(&"surface_model"))
	assert_int(_count("source.update")).is_equal(1)
	assert_bool(bool(_params["source.update"]["surface_model"])).is_true()
	assert_str(String(_params["source.update"]["source_id"])).is_equal("t-file")


func test_an_err_flips_the_check_box_back() -> void:
	_seed()
	_replies["alignment.update"] = _err("E_BAD_PARAMS", "Synthetic refusal")
	var panel := await _make_panel()
	Session.selection().select(SelectionState.KIND_ALIGNMENT, "al-1")
	await _settle()
	await _click(panel.field(&"profile_idealised"))
	assert_int(_count("alignment.update")).is_equal(1)
	# The reply rebuilt the row: the box is read again from the panel, flipped back to the stored value.
	var check := panel.field(&"profile_idealised") as CheckBox
	assert_bool(check.button_pressed).is_false()
	assert_bool(check.disabled).is_false()
	assert_array(Array(_statuses)).contains(["Synthetic refusal"])


func test_a_check_box_is_pending_and_disabled_until_its_reply_and_a_second_click_sends_nothing() -> void:
	_seed()
	_held_reply = _res(_updated_alignment({"alignment_id": "al-1", "profile_idealised": true}).result)
	_replies["alignment.update"] = Callable(self, "_held")
	var panel := await _make_panel()
	Session.selection().select(SelectionState.KIND_ALIGNMENT, "al-1")
	await _settle()
	await _click(panel.field(&"profile_idealised"))
	assert_bool(panel.is_pending(&"profile_idealised")).is_true()
	assert_bool((panel.field(&"profile_idealised") as CheckBox).disabled).is_true()
	await _click(panel.field(&"profile_idealised"))
	assert_int(_count("alignment.update")).is_equal(1)
	_gate[0] = true
	await _settle()
	assert_bool(panel.is_pending(&"profile_idealised")).is_false()
	var check := panel.field(&"profile_idealised") as CheckBox
	assert_bool(check.disabled).is_false()
	assert_bool(check.button_pressed).is_true()


# --- the Details (AC 5) -------------------------------------------------------------------------------------------------

func test_details_are_closed_by_default_and_ask_for_nothing() -> void:
	_seed()
	var panel := await _make_panel()
	Session.selection().select(SelectionState.KIND_SOURCE, "t-file")
	await _settle()
	assert_bool(panel.details_open()).is_false()
	assert_str(panel.details_toggle().text).is_equal(_DETAILS_CLOSED)
	assert_int(_count("source.get")).is_equal(0)
	assert_object(panel.field(&"origin")).is_null()


func test_opening_a_source_details_asks_once_shows_loading_then_the_file_origin_rows() -> void:
	_seed()
	_held_reply = _res(_detail_file())
	_replies["source.get"] = Callable(self, "_held")
	var panel := await _make_panel()
	Session.selection().select(SelectionState.KIND_SOURCE, "t-file")
	await _settle()
	await _click(panel.details_toggle())
	assert_bool(panel.details_open()).is_true()
	assert_str(panel.details_toggle().text).is_equal(_DETAILS_OPEN)
	assert_int(_count("source.get")).is_equal(1)
	assert_str(String(_params["source.get"]["source_id"])).is_equal("t-file")
	assert_bool(panel.is_loading_details()).is_true()
	assert_str(_label_text(panel, &"details_loading")).is_equal("Loading…")
	_gate[0] = true
	await _settle()
	assert_bool(panel.is_loading_details()).is_false()
	assert_object(panel.field(&"details_loading")).is_null()
	# The Origin row shows the file name only; the full path is the tooltip (T-143 review decision 1).
	assert_str(_label_text(panel, &"origin")).is_equal("synthetic_cutting.xml")
	assert_str(panel.field(&"origin").tooltip_text).is_equal("/projects/in/synthetic_cutting.xml")
	assert_str(_label_text(panel, &"declared_crs")).is_equal("EPSG:5514")
	assert_str(_label_text(panel, &"effective_crs")).is_equal("EPSG:5514")
	assert_str(_label_text(panel, &"transformation")).is_equal("none")
	assert_str(_label_text(panel, &"coordinate_order")).is_equal("auto")
	assert_str(_label_text(panel, &"linear_unit_m")).is_equal("1 m")
	assert_str(_label_text(panel, &"clip")).is_equal("Corridor, 250 m")
	assert_str(_label_text(panel, &"point_classes")).is_equal("2, 7")
	assert_str(_label_text(panel, &"display_resolution_m")).is_equal("—")
	assert_str(_label_text(panel, &"nodata")).is_equal("—")
	assert_str(_label_text(panel, &"resolution")).is_equal("1.00 m")
	assert_str(_label_text(panel, &"objects")).is_equal("1")
	assert_str(_label_text(panel, &"tool_version")).is_equal("0.1.0")
	assert_str(_line_text(panel, &"source_id")).is_equal("t-file")
	assert_str(_label_text(panel, &"warnings")).is_equal("Synthetic warning")


func test_a_provider_origin_shows_the_provider_and_its_query_keys() -> void:
	_seed()
	_replies["source.get"] = _res(_detail_provider())
	var panel := await _make_panel()
	Session.selection().select(SelectionState.KIND_SOURCE, "t-provider")
	await _settle()
	await _click(panel.details_toggle())
	var origin := _label_text(panel, &"origin")
	assert_str(origin).contains("Provider: cuzk-dmr5g")
	assert_str(origin).contains("resolution: ")
	assert_str(_label_text(panel, &"resolution")).is_equal("30.00 m")


func test_reopening_within_the_session_uses_the_cache() -> void:
	_seed()
	_replies["source.get"] = _res(_detail_file())
	var panel := await _make_panel()
	Session.selection().select(SelectionState.KIND_SOURCE, "t-file")
	await _settle()
	await _click(panel.details_toggle())
	assert_int(_count("source.get")).is_equal(1)
	await _click(panel.details_toggle())
	assert_bool(panel.details_open()).is_false()
	await _click(panel.details_toggle())
	assert_bool(panel.details_open()).is_true()
	assert_int(_count("source.get")).is_equal(1)
	assert_str(_label_text(panel, &"origin")).is_equal("synthetic_cutting.xml")


func test_a_detail_error_shows_the_fallback_sentence_and_the_backend_message() -> void:
	_seed()
	_replies["source.get"] = _err("E_NOT_FOUND", "Synthetic missing")
	var panel := await _make_panel()
	Session.selection().select(SelectionState.KIND_SOURCE, "t-file")
	await _settle()
	await _click(panel.details_toggle())
	assert_str(_label_text(panel, &"details_error")).is_equal("Details could not be loaded.")
	assert_array(Array(_statuses)).contains(["Synthetic missing"])


func test_the_open_state_survives_a_subject_change_of_the_same_kind() -> void:
	_seed()
	_replies["source.get"] = _res(_detail_file())
	var panel := await _make_panel()
	Session.selection().select(SelectionState.KIND_SOURCE, "t-file")
	await _settle()
	await _click(panel.details_toggle())
	Session.selection().select(SelectionState.KIND_SOURCE, "i-file")
	await _settle()
	assert_bool(panel.details_open()).is_true()
	assert_str(panel.details_toggle().text).is_equal(_DETAILS_OPEN)
	Session.selection().select(SelectionState.KIND_ALIGNMENT, "al-1")
	await _settle()
	assert_bool(panel.details_open()).is_false()
	assert_object(panel.field(&"alignment_id")).is_null()


func test_an_alignment_details_show_its_id_and_its_stations_in_metres() -> void:
	_seed()
	var panel := await _make_panel()
	Session.selection().select(SelectionState.KIND_ALIGNMENT, "al-1")
	await _settle()
	await _click(panel.details_toggle())
	assert_str(_line_text(panel, &"alignment_id")).is_equal("al-1")
	assert_str(_label_text(panel, &"station_start")).is_equal("0.000")
	assert_str(_label_text(panel, &"station_end")).is_equal("18184.970")


func test_the_project_details_show_the_project_id_and_the_precise_base_point() -> void:
	_seed()
	var panel := await _make_panel()
	await _click(panel.details_toggle())
	assert_str(_line_text(panel, &"project_id")).is_equal("p-synthetic")
	assert_str(_label_text(panel, &"base_point_precise")).is_equal("E %s · N %s · H %s" % [str(1.0), str(2.0), str(3.0)])


# --- the removal (AC 6) -------------------------------------------------------------------------------------------------

func test_the_remove_button_emits_remove_requested_with_the_id() -> void:
	_seed()
	var panel := await _make_panel()
	panel.remove_requested.connect(_record_removal)
	Session.selection().select(SelectionState.KIND_SOURCE, "t-file")
	await _settle()
	assert_str(panel.remove_button().text).is_equal("Remove from project…")
	await _click(panel.remove_button())
	assert_array(Array(_removed)).is_equal(["t-file"])
	panel.remove_requested.disconnect(_record_removal)


func test_the_remove_button_is_absent_for_the_project_and_an_alignment() -> void:
	_seed()
	var panel := await _make_panel()
	assert_object(panel.remove_button()).is_null()
	Session.selection().select(SelectionState.KIND_ALIGNMENT, "al-1")
	await _settle()
	assert_object(panel.remove_button()).is_null()


func test_the_shell_dialog_names_the_source_and_confirming_returns_the_panel_to_the_project() -> void:
	var shell := await _make_shell()
	_seed()
	_replies["source.remove"] = _res({"source_id": "t-file", "kind": "terrain"})
	var panel := shell.inspector_panel()
	Session.selection().select(SelectionState.KIND_SOURCE, "t-file")
	await _settle()
	await _click(panel.remove_button())
	assert_bool(shell.remove_source_dialog().visible).is_true()
	assert_str(shell.remove_source_dialog().dialog_text).contains("Remove “Synthetic cutting” from the project?")
	shell.remove_source_dialog().confirmed.emit()
	await _settle()
	assert_array(Array(_requests)).contains(["source.remove"])
	assert_str(String(panel.subject())).is_equal("project")
	assert_object(panel.remove_button()).is_null()


func _record_removal(source_id: String) -> void:
	_removed.append(source_id)


# --- the refresh (AC 7) --------------------------------------------------------------------------------------------------

func test_a_renamed_shown_source_updates_its_name_row() -> void:
	_seed()
	var panel := await _make_panel()
	Session.selection().select(SelectionState.KIND_SOURCE, "t-file")
	await _settle()
	var renamed := _fixture_sources()
	renamed[0]["name"] = "Renamed cutting"
	_replies["source.list"] = _res({"sources": renamed})
	await Session.fetch_sources()
	await _settle()
	assert_str(_line_text(panel, &"name")).is_equal("Renamed cutting")


func test_a_rebuild_while_the_name_field_has_focus_waits_until_the_focus_leaves() -> void:
	_seed()
	var panel := await _make_panel()
	Session.selection().select(SelectionState.KIND_SOURCE, "t-file")
	await _settle()
	var edit := panel.field(&"name") as LineEdit
	await _click(edit)
	assert_bool(edit.has_focus()).is_true()
	var renamed := _fixture_sources()
	renamed[0]["name"] = "Renamed while focused"
	_replies["source.list"] = _res({"sources": renamed})
	await Session.fetch_sources()
	await _settle()
	assert_bool(panel.field(&"name") == edit).is_true()
	assert_str(edit.text).is_equal("Synthetic cutting")
	# The text is the old one, unchanged: leaving the field sends nothing, and the rebuild shows the listed name.
	edit.release_focus()
	await _settle()
	assert_int(_count("source.update")).is_equal(0)
	assert_bool(panel.field(&"name") == edit).is_false()
	assert_str(_line_text(panel, &"name")).is_equal("Renamed while focused")


## T-357: an addon's section is made again with each rebuild, so a number being typed in it was lost to any change that arrived meanwhile.
func test_a_rebuild_waits_while_a_field_of_an_addons_section_is_typed_in_until_enter() -> void:
	_seed()
	var panel := await _make_panel()
	Session.selection().select(SelectionState.KIND_SOURCE, "t-file")
	await _settle()
	var made: Array[LineEdit] = []
	var attach := func(_kind: StringName, _id: String) -> void:
		var edit := LineEdit.new()
		edit.text = "100"
		panel.content().add_child(edit)
		made.append(edit)
	panel.rebuilt.connect(attach)
	attach.call(&"source", "t-file")
	var field := made[0]
	field.grab_focus()
	EventBus.project_state_changed.emit()
	await _settle()
	assert_int(made.size()).is_equal(1)
	field.text = "80"
	field.text_changed.emit("80")
	EventBus.project_state_changed.emit()
	await _settle()
	assert_int(made.size()).is_equal(1)
	assert_str(field.text).is_equal("80")
	field.text_submitted.emit("80")
	await _settle()
	assert_int(made.size()).is_equal(2)
	# A field left without Enter lets the waiting rebuild go too.
	made[1].grab_focus()
	made[1].text_changed.emit("9")
	EventBus.project_state_changed.emit()
	await _settle()
	assert_int(made.size()).is_equal(2)
	made[1].release_focus()
	await _settle()
	assert_int(made.size()).is_equal(3)


func test_a_removed_source_returns_the_panel_to_the_project() -> void:
	_seed()
	_replies["source.remove"] = _res({"source_id": "t-file", "kind": "terrain"})
	var panel := await _make_panel()
	Session.selection().select(SelectionState.KIND_SOURCE, "t-file")
	await _settle()
	assert_bool(await Session.remove_source("t-file")).is_true()
	await _settle()
	assert_str(String(panel.subject())).is_equal("project")


# --- the focus (AC 8) ---------------------------------------------------------------------------------------------------

## T-162 guard helpers: a focusable control lies in a focus region, and a region's interactive control takes focus (so Tab reaches it).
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


func _interactive_without_focus(node: Node, found: PackedStringArray) -> void:
	if node is Window:
		return
	if node is CanvasItem and not (node as CanvasItem).visible:
		return
	var interactive := node is BaseButton or node is Range or node is LineEdit or node is TextEdit
	if interactive and node is Control and (node as Control).focus_mode == Control.FOCUS_NONE:
		found.append(String(node.get_path()))
	for child: Node in node.get_children():
		_interactive_without_focus(child, found)


## T-162 (acceptance 6): with a source's details open, every focusable control of the shell lies in a region, every interactive control of the
## Inspector takes focus, and Tab reaches each of the Inspector's focusable controls.
func test_the_focus_guard_passes_with_the_inspector_showing_a_source_with_details_open() -> void:
	var shell := await _make_shell()
	_seed()
	_replies["source.get"] = _res(_detail_file())
	var spy := SpyTransport.new()
	auto_free(spy)
	shell.bind_playback(spy)
	Session.selection().select(SelectionState.KIND_SOURCE, "t-file")
	await _settle()
	shell.inspector_panel().set_details_open(true)
	await _settle()
	var regions := shell.focus_regions()
	var found := PackedStringArray()
	_focusable_outside_regions(shell, regions, found)
	assert_array(Array(found)).append_failure_message("focusable controls outside a region: %s" % ", ".join(found)).is_empty()
	var unfocusable := PackedStringArray()
	_interactive_without_focus(regions.root(&"inspector"), unfocusable)
	assert_array(Array(unfocusable)).append_failure_message("Inspector controls unreachable by Tab: %s" % ", ".join(unfocusable)).is_empty()
	var controls := regions.focusables(&"inspector")
	assert_bool(controls.is_empty()).is_false()
	regions.focus(&"inspector")
	var reached: Array[Control] = []
	for step in controls.size():
		var owner := get_viewport().gui_get_focus_owner()
		if not reached.has(owner):
			reached.append(owner)
		regions.cycle(true)
	assert_int(reached.size()).append_failure_message("Tab reaches each Inspector control").is_equal(controls.size())
	shell.bind_playback(null)


## The reply to `source.update` one frame late, as the backend answers, so the name field is released before the rebuild frees it (T-162).
func _updated_source_next_frame(params: Dictionary) -> IpcEnvelope:
	await get_tree().process_frame
	return _updated_source(params)


func test_after_enter_in_the_name_field_space_toggles_the_playback() -> void:
	var shell := await _make_shell()
	_seed()
	_replies["source.update"] = Callable(self, "_updated_source_next_frame")
	var spy := SpyTransport.new()
	auto_free(spy)
	shell.bind_playback(spy)
	var panel := shell.inspector_panel()
	Session.selection().select(SelectionState.KIND_SOURCE, "t-file")
	await _settle()
	var edit := panel.field(&"name") as LineEdit
	await _click(edit)
	await _clear_field(edit)
	await _type_text("Space name")
	get_viewport().push_input(_key(KEY_ENTER))
	await _settle()
	assert_bool((panel.field(&"name") as LineEdit).has_focus()).is_false()
	await _send_key(KEY_SPACE)
	assert_array(Array(spy.calls)).is_equal(["toggle"])
	shell.bind_playback(null)


## A press in the 3D view takes the focus from the name field: the typed name is committed on the way out, and Space reaches the
## transport again (T-143 review decision 2). The press itself reaches the view.
func test_a_press_in_the_view_releases_the_name_field_and_space_reaches_the_transport() -> void:
	var shell := await _make_shell()
	_seed()
	_replies["source.update"] = Callable(self, "_updated_source")
	var spy := SpyTransport.new()
	auto_free(spy)
	shell.bind_playback(spy)
	var panel := shell.inspector_panel()
	Session.selection().select(SelectionState.KIND_SOURCE, "t-file")
	await _settle()
	var edit := panel.field(&"name") as LineEdit
	await _click(edit)
	await _clear_field(edit)
	await _type_text("Viewed name")
	assert_bool(shell.shortcuts_allowed()).is_false()
	await _click_at(shell.view_rect().get_center())
	# The commit rebuilt the row, so the old field is gone; the click on the view gives the focus back to the view (T-162).
	assert_object(get_viewport().gui_get_focus_owner()).is_same(shell.view_container())
	assert_int(_count("source.update")).is_equal(1)
	assert_str(String(_params["source.update"]["name"])).is_equal("Viewed name")
	assert_bool(shell.shortcuts_allowed()).is_true()
	await _send_key(KEY_SPACE)
	assert_array(Array(spy.calls)).is_equal(["toggle"])
	shell.bind_playback(null)


## Esc on a read-only id row releases its focus, so the shortcuts come back (T-143 review decision 2).
func test_escape_on_a_read_only_id_row_releases_it_and_the_shortcuts_come_back() -> void:
	var shell := await _make_shell()
	_seed()
	var spy := SpyTransport.new()
	auto_free(spy)
	shell.bind_playback(spy)
	var panel := shell.inspector_panel()
	Session.selection().select(SelectionState.KIND_ALIGNMENT, "al-1")
	await _settle()
	await _click(panel.details_toggle())
	var id_row := panel.field(&"alignment_id") as LineEdit
	await _click(id_row)
	assert_bool(id_row.has_focus()).is_true()
	assert_bool(shell.shortcuts_allowed()).is_false()
	await _send_key(KEY_ESCAPE)
	assert_bool(id_row.has_focus()).is_false()
	assert_bool(shell.shortcuts_allowed()).is_true()
	await _send_key(KEY_SPACE)
	assert_array(Array(spy.calls)).is_equal(["toggle"])
	shell.bind_playback(null)


# --- amendment 1: a subject change commits the pending edit ---------------------------------------------------------------

func test_a_subject_change_commits_a_typed_name_to_the_old_subject_and_shows_the_new_one() -> void:
	_seed()
	_replies["alignment.update"] = Callable(self, "_updated_alignment")
	var panel := await _make_panel()
	Session.selection().select(SelectionState.KIND_ALIGNMENT, "al-1")
	await _settle()
	var edit := panel.field(&"name") as LineEdit
	await _click(edit)
	await _clear_field(edit)
	await _type_text("Typed before the change")
	# The selection changes without touching the field, as a click on another Layers row does.
	Session.selection().select(SelectionState.KIND_ALIGNMENT, "al-2")
	# The explicit commit runs inside the selection's own signal, so the update is asked before any frame passes (amendment 1).
	assert_int(_count("alignment.update")).is_equal(1)
	await _settle()
	assert_int(_count("alignment.update")).is_equal(1)
	assert_str(String(_params["alignment.update"]["alignment_id"])).is_equal("al-1")
	assert_str(String(_params["alignment.update"]["name"])).is_equal("Typed before the change")
	assert_str(panel.subject_id()).is_equal("al-2")
	assert_str(panel.heading().text).is_equal("Alignment")
	assert_str(_line_text(panel, &"name")).is_equal("")


func test_an_invalid_typed_name_at_a_subject_change_is_reported_in_the_status_bar() -> void:
	_seed()
	var panel := await _make_panel()
	Session.selection().select(SelectionState.KIND_ALIGNMENT, "al-1")
	await _settle()
	var edit := panel.field(&"name") as LineEdit
	await _click(edit)
	await _clear_field(edit)
	Session.selection().select(SelectionState.KIND_ALIGNMENT, "al-2")
	await _settle()
	assert_int(_count("alignment.update")).is_equal(0)
	# The status sentence names the subject the text was typed into (T-143 review decision 8).
	assert_array(Array(_statuses)).contains(["“Kralupy line”: " + _NAME_ERROR])
	assert_str(panel.subject_id()).is_equal("al-2")


func test_a_name_of_only_zero_width_characters_is_refused_inline() -> void:
	_seed()
	_replies["alignment.update"] = Callable(self, "_updated_alignment")
	var panel := await _make_panel()
	Session.selection().select(SelectionState.KIND_ALIGNMENT, "al-1")
	await _settle()
	var edit := panel.field(&"name") as LineEdit
	await _click(edit)
	await _clear_field(edit)
	await _type_text(String.chr(0x200B) + String.chr(0xFEFF) + " " + String.chr(0x2060))
	await _send_key(KEY_ENTER)
	assert_int(_count("alignment.update")).is_equal(0)
	assert_str(panel.error_label(&"name").text).is_equal("A name needs at least one visible character.")
	assert_bool(panel.error_label(&"name").visible).is_true()
	assert_bool(edit.has_focus()).is_true()
	edit.release_focus()
	await _settle()


func test_an_enter_that_sends_nothing_shows_the_stripped_text() -> void:
	_seed()
	_replies["alignment.update"] = Callable(self, "_updated_alignment")
	var panel := await _make_panel()
	Session.selection().select(SelectionState.KIND_ALIGNMENT, "al-1")
	await _settle()
	var edit := panel.field(&"name") as LineEdit
	await _click(edit)
	await _clear_field(edit)
	await _type_text("  Kralupy line  ")
	await _send_key(KEY_ENTER)
	assert_int(_count("alignment.update")).is_equal(0)
	assert_str(edit.text).is_equal("Kralupy line")
	assert_bool(edit.has_focus()).is_false()


func test_typing_after_a_refused_enter_hides_the_error() -> void:
	_seed()
	var panel := await _make_panel()
	Session.selection().select(SelectionState.KIND_ALIGNMENT, "al-1")
	await _settle()
	var edit := panel.field(&"name") as LineEdit
	await _click(edit)
	await _clear_field(edit)
	await _send_key(KEY_ENTER)
	assert_bool(panel.error_label(&"name").visible).is_true()
	await _click(edit)
	await _type_text("x")
	assert_bool(panel.error_label(&"name").visible).is_false()
	assert_str(panel.error_label(&"name").text).is_equal("")
	edit.release_focus()
	await _settle()


# --- the Session seam (T-143) -------------------------------------------------------------------------------------------

func test_update_alignment_replaces_its_entry_and_emits_alignments_changed() -> void:
	_seed()
	_replies["alignment.update"] = Callable(self, "_updated_alignment")
	var changes := [0]
	var count_change := func() -> void:
		changes[0] += 1
	EventBus.alignments_changed.connect(count_change)
	var summary: Variant = await Session.update_alignment("al-1", {"profile_idealised": true})
	EventBus.alignments_changed.disconnect(count_change)
	assert_bool(summary is Dictionary).is_true()
	assert_bool(bool((Session.alignments()[0] as Dictionary)["profile_idealised"])).is_true()
	assert_bool(changes[0] >= 1).is_true()
	assert_str(String(_params["alignment.update"]["alignment_id"])).is_equal("al-1")


func test_update_alignment_on_an_error_returns_null_and_emits_backend_error() -> void:
	_seed()
	_replies["alignment.update"] = _err("E_NOT_FOUND", "Synthetic missing")
	var codes: Array = []
	var record := func(code: String, _message: String) -> void:
		codes.append(code)
	EventBus.backend_error.connect(record)
	var summary: Variant = await Session.update_alignment("al-9", {"name": "X"})
	EventBus.backend_error.disconnect(record)
	assert_object(summary).is_null()
	assert_array(codes).is_equal(["E_NOT_FOUND"])


func test_fetch_source_detail_caches_per_id_and_a_list_change_drops_the_cache() -> void:
	_seed()
	_replies["source.get"] = _res(_detail_file())
	var first: Dictionary = await Session.fetch_source_detail("t-file")
	assert_str(String(first["effective_crs"])).is_equal("EPSG:5514")
	await Session.fetch_source_detail("t-file")
	assert_int(_count("source.get")).is_equal(1)
	# A rename is a source_list_changed: the cached detail is dropped, so the next read asks again.
	_replies["source.update"] = Callable(self, "_updated_source")
	await Session.update_source("t-file", {"name": "Renamed"})
	await Session.fetch_source_detail("t-file")
	assert_int(_count("source.get")).is_equal(2)


func test_fetch_source_detail_is_dropped_by_a_project_change() -> void:
	_seed()
	_replies["source.get"] = _res(_detail_file())
	await Session.fetch_source_detail("t-file")
	Session.replace_project({"project_id": "p-other", "crs": null, "base_point": null, "alignments": []}, PackedStringArray())
	await Session.fetch_source_detail("t-file")
	assert_int(_count("source.get")).is_equal(2)


## A detail reply still in flight when the source list changes is not stored: the next read asks the backend again (the generation guard).
func test_a_detail_reply_in_flight_across_a_list_change_is_not_cached() -> void:
	_seed()
	_held_reply = _res(_detail_file())
	_replies["source.get"] = Callable(self, "_held")
	var done := [false]
	var fetch := func() -> void:
		await Session.fetch_source_detail("t-file")
		done[0] = true
	fetch.call()
	await _settle()
	assert_int(_count("source.get")).is_equal(1)
	_replies["source.list"] = _res({"sources": _fixture_sources()})
	await Session.fetch_sources()
	_gate[0] = true
	await _settle()
	assert_bool(done[0]).is_true()
	await Session.fetch_source_detail("t-file")
	assert_int(_count("source.get")).is_equal(2)


func test_fetch_source_detail_on_an_error_returns_an_empty_dictionary() -> void:
	_seed()
	_replies["source.get"] = _err("E_NOT_FOUND", "Synthetic missing")
	var detail: Dictionary = await Session.fetch_source_detail("t-file")
	assert_bool(detail.is_empty()).is_true()
	assert_array(Array(_statuses)).is_empty()


func test_plain_numbers_read_without_fixed_decimals() -> void:
	assert_str(Fmt.number(250.0, -1)).is_equal("250")
	assert_str(Fmt.number(0.5, -1)).is_equal("0.5")
	assert_str(Fmt.number(0.25, -1)).is_equal("0.25")
	assert_str(Fmt.number(1.0, -1)).is_equal("1")


func test_the_transformation_shows_its_accuracy_only_when_it_has_a_transformation_and_an_accuracy() -> void:
	assert_str(InspectorPanel._transformation_text({"transformation": "none", "transformation_accuracy_m": 0.5})).is_equal("none")
	assert_str(InspectorPanel._transformation_text({"transformation": "EPSG:5514 to 4258", "transformation_accuracy_m": 0.5})) \
		.is_equal("EPSG:5514 to 4258 ± 0.5 m")
	assert_str(InspectorPanel._transformation_text({"transformation": "EPSG:5514 to 4258", "transformation_accuracy_m": 0.0})) \
		.is_equal("EPSG:5514 to 4258")
	assert_str(InspectorPanel._transformation_text({"transformation": "EPSG:5514 to 4258", "transformation_accuracy_m": null})) \
		.is_equal("EPSG:5514 to 4258")


func test_the_attribution_field_shows_its_placeholder() -> void:
	_seed()
	var panel := await _make_panel()
	Session.selection().select(SelectionState.KIND_SOURCE, "t-file")
	await _settle()
	assert_str((panel.field(&"attribution") as LineEdit).placeholder_text).is_equal("Who to credit when the data is shown")


# --- the theme and the shell (AC 11 in part) -------------------------------------------------------------------------------

func test_a_theme_switch_redraws_the_caption_and_the_remove_colours() -> void:
	_seed()
	var panel := await _make_panel()
	var host := panel.get_parent() as Control
	Session.selection().select(SelectionState.KIND_SOURCE, "t-file")
	await _settle()
	var sandbox := load(_SANDBOX_THEME) as Theme
	host.theme = sandbox
	await _settle()
	var caption := panel.field(&"name").get_parent().get_node("Caption") as Label
	assert_that(caption.get_theme_color(&"font_color")).is_equal(sandbox.get_color(&"caption", &"InspectorPanel"))
	assert_that(panel.remove_button().get_theme_color(&"font_color")).is_equal(sandbox.get_color(&"danger", &"InspectorPanel"))
	var engineering := load(_THEME) as Theme
	host.theme = engineering
	await _settle()
	caption = panel.field(&"name").get_parent().get_node("Caption") as Label
	assert_that(caption.get_theme_color(&"font_color")).is_equal(engineering.get_color(&"caption", &"InspectorPanel"))
	assert_that(panel.remove_button().get_theme_color(&"font_color")).is_equal(engineering.get_color(&"danger", &"InspectorPanel"))
	assert_that(sandbox.get_color(&"caption", &"InspectorPanel")).is_not_equal(engineering.get_color(&"caption", &"InspectorPanel"))

func test_the_inspector_tokens_are_in_both_themes() -> void:
	for path: String in [_THEME, _SANDBOX_THEME]:
		var theme := load(path) as Theme
		assert_bool(theme.has_color(&"caption", &"InspectorPanel")).append_failure_message(path).is_true()
		assert_bool(theme.has_color(&"error", &"InspectorPanel")).append_failure_message(path).is_true()
		assert_bool(theme.has_color(&"danger", &"InspectorPanel")).append_failure_message(path).is_true()
		assert_bool(theme.has_constant(&"row_gap", &"InspectorPanel")).append_failure_message(path).is_true()


func test_the_shell_mounts_the_inspector_in_the_right_dock_and_hides_its_placeholder() -> void:
	var shell := await _make_shell()
	var panel := shell.inspector_panel()
	assert_object(panel).is_not_null()
	assert_bool(panel.is_inside_tree()).is_true()
	assert_str(panel.heading().text).is_equal("Project")


func test_a_picked_building_shows_its_card_with_its_height_in_words_and_no_details() -> void:
	var before := Origin.base_point()
	Origin.set_base_point(-746250.0, -1025000.0, 178.5)
	var panel := await _make_panel()
	Session.select_context_object({
		"id": "b-1", "kind": "buildings", "subclass": "house", "source_id": "b-harbour", "source_name": "Harbour blocks",
		"height_m": 12.0, "height_rule": "floors", "foot_y": 0.5, "roof_y": 12.5,
		"inputs": {"floors": 4, "storey_m": 3.0, "attribute": "building:levels", "value": "4"},
	})
	await _settle()
	assert_str(String(panel.subject())).is_equal("context")
	assert_str(panel.subject_id()).is_equal("b-1")
	# The heading names the subclass; the Kind row keeps the kind.
	assert_str(panel.heading().text).is_equal("House")
	assert_str(_label_text(panel, &"kind")).is_equal("Buildings")
	assert_str(_label_text(panel, &"subclass")).is_equal("house")
	assert_str(_label_text(panel, &"source")).is_equal("Harbour blocks")
	assert_str((panel.field(&"source") as Label).tooltip_text).is_equal("Harbour blocks")
	assert_str(_label_text(panel, &"height")).is_equal("Height 12.0 m: from the number of floors (4 × 3 m)")
	# The rows give elevations above the height datum: the card's relative heights plus the base point's height (T-155 decision 6).
	assert_str(((panel.field(&"foot_y").get_parent()).get_node("Caption") as Label).text).is_equal("Foot elevation")
	assert_str(_label_text(panel, &"foot_y")).is_equal("179.00 m")
	assert_str(_label_text(panel, &"roof_y")).is_equal("191.00 m")
	assert_str(_line_text(panel, &"guid")).is_equal("b-1")
	Session.selection().clear()
	await _settle()
	assert_str(String(panel.subject())).is_equal("project")
	assert_dict(Session.context_object()).is_empty()
	Origin.set_base_point(before.x, before.y, before.z)


# --- the focus after an edit (T-162, round 3) -------------------------------------------------------------------------

## The reply to `alignment.update` three frames late, as a backend that answers after a few frames does.
func _updated_alignment_three_frames(params: Dictionary) -> IpcEnvelope:
	for _frame in 3:
		await get_tree().process_frame
	return _updated_alignment(params)


## T-162 (round 3, item 3): Tab out of the Name field, whose reply comes three frames late, ends on the next field. The rebuild that the reply
## triggers gives the focus back to the field it was on, by its place, not to the region's first control.
func test_tab_out_of_name_with_a_delayed_reply_ends_on_the_next_field() -> void:
	var shell := await _make_shell()
	_seed()
	_replies["alignment.update"] = Callable(self, "_updated_alignment_three_frames")
	var panel := shell.inspector_panel()
	Session.selection().select(SelectionState.KIND_ALIGNMENT, "al-1")
	await _settle()
	var edit := panel.field(&"name") as LineEdit
	await _click(edit)
	await _clear_field(edit)
	await _type_text("Delayed name")
	await _send_key(KEY_TAB)
	for _frame in 6:
		await get_tree().process_frame
	await _settle()
	assert_int(_count("alignment.update")).is_equal(1)
	var next := panel.field(&"profile_idealised")
	assert_object(next).append_failure_message("the profile check is not shown").is_not_null()
	assert_object(get_viewport().gui_get_focus_owner()).append_failure_message("the focus went back to Name").is_same(next)
	shell.close_dialogs()


## T-162 (round 3, item 3): Enter commits the name and sends the focus to the view.
func test_enter_commits_the_name_and_returns_the_focus_to_the_view() -> void:
	var shell := await _make_shell()
	_seed()
	_replies["alignment.update"] = Callable(self, "_updated_alignment")
	var panel := shell.inspector_panel()
	Session.selection().select(SelectionState.KIND_ALIGNMENT, "al-1")
	await _settle()
	var edit := panel.field(&"name") as LineEdit
	await _click(edit)
	await _clear_field(edit)
	await _type_text("Entered name")
	await _send_key(KEY_ENTER)
	await _settle()
	assert_int(_count("alignment.update")).is_equal(1)
	assert_str(String(_params["alignment.update"]["name"])).is_equal("Entered name")
	assert_object(get_viewport().gui_get_focus_owner()).append_failure_message("Enter did not return the focus to the view").is_same(shell.view_container())
	shell.close_dialogs()


## T-162 (round 3, item 3): Escape restores the stored name, sends nothing, and returns the focus to the view.
func test_escape_restores_the_stored_name_and_returns_the_focus_to_the_view() -> void:
	var shell := await _make_shell()
	_seed()
	_replies["alignment.update"] = Callable(self, "_updated_alignment")
	var panel := shell.inspector_panel()
	Session.selection().select(SelectionState.KIND_ALIGNMENT, "al-1")
	await _settle()
	var edit := panel.field(&"name") as LineEdit
	var stored := edit.text
	await _click(edit)
	await _clear_field(edit)
	await _type_text("Abandoned name")
	await _send_key(KEY_ESCAPE)
	await _settle()
	assert_int(_count("alignment.update")).append_failure_message("Escape sent the edit").is_equal(0)
	assert_str((panel.field(&"name") as LineEdit).text).is_equal(stored)
	assert_object(get_viewport().gui_get_focus_owner()).append_failure_message("Escape did not return the focus to the view").is_same(shell.view_container())
	shell.close_dialogs()


## T-162 (round 3, item 12): F6 out of the Name field abandons the edit: no request is sent, the text is restored, and the focus moves on from
## the Inspector. This is the test of the F6 branch of the Inspector's input.
func test_f6_out_of_the_name_field_sends_no_request_and_restores_the_text() -> void:
	var shell := await _make_shell()
	_seed()
	_replies["alignment.update"] = Callable(self, "_updated_alignment")
	var panel := shell.inspector_panel()
	Session.selection().select(SelectionState.KIND_ALIGNMENT, "al-1")
	await _settle()
	var edit := panel.field(&"name") as LineEdit
	var stored := edit.text
	await _click(edit)
	await _clear_field(edit)
	await _type_text("Changed by F6")
	await _send_key(KEY_F6)
	await _settle()
	assert_int(_count("alignment.update")).append_failure_message("F6 sent the edit").is_equal(0)
	assert_str((panel.field(&"name") as LineEdit).text).append_failure_message("F6 did not restore the text").is_equal(stored)
	assert_str(String(shell.focus_regions().current())).append_failure_message("F6 did not move the focus on").is_not_equal("inspector")
	shell.close_dialogs()


## T-321: an addon's section marked to be kept stays the same node while the same subject is drawn again, with its focus; another subject frees it.
func test_a_section_marked_to_be_kept_outlives_a_rebuild_of_its_subject() -> void:
	_seed()
	var panel := await _make_panel()
	Session.selection().select(SelectionState.KIND_ALIGNMENT, String(Session.alignments()[0]["alignment_id"]))
	await _settle()
	var kept := LineEdit.new()
	kept.set_meta(InspectorPanel.KEEP_META, true)
	var plain := Label.new()
	panel.content().add_child(kept)
	panel.content().add_child(plain)
	kept.grab_focus()
	panel._queue_rebuild()
	await _settle()
	assert_bool(is_instance_valid(plain)).is_false()
	assert_bool(is_instance_valid(kept) and kept.get_parent() == panel.content() and kept.has_focus()).is_true()
	Session.selection().select(SelectionState.KIND_ALIGNMENT, String(Session.alignments()[1]["alignment_id"]))
	await _settle()
	assert_bool(is_instance_valid(kept)).is_false()

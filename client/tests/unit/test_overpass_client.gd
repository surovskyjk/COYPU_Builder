extends GdUnitTestSuite
## OpenStreetMap through Overpass, the client side (T-154 C): the server address in the user's settings (its rules, its file, its
## defaults), the Settings block typed, kept and reset with key presses, the ODbL note given once per session in its own message
## dialog, and the shell's wiring. Keys go through the viewport of the control that holds focus. Files go to `user://` under
## test-only names and are removed afterwards, and the real `user://settings.cfg` is never touched.

const DEFAULT_URL := "https://overpass-api.de/api/interpreter"
const MIRROR_URL := "https://mirror.example.org/api/interpreter"
const REFUSED_URL := "http://overpass-api.de/api/interpreter"
const ABSOLUTE_PROJECT := "user://t154c_overpass_project.coypub"

var _paths: Array[String] = []
var _statuses: Array[String] = []


func after_test() -> void:
	for path in _paths:
		DirAccess.remove_absolute(ProjectSettings.globalize_path(path))
	_paths.clear()
	if EventBus.status_message.is_connected(_record_status):
		EventBus.status_message.disconnect(_record_status)
	_statuses.clear()
	Session.set_source_request_override(Callable())
	Session._odbl_noted = false
	Session._odbl_checking = false
	Session._source_details.clear()
	Session._sources.clear()
	Session.replace_project({}, PackedStringArray())


func _temp_path() -> String:
	var path := "user://t154c_overpass_%d_%d.cfg" % [Time.get_ticks_usec(), _paths.size()]
	_paths.append(path)
	return path


func _write_raw(path: String, text: String) -> void:
	var file := FileAccess.open(path, FileAccess.WRITE)
	file.store_string(text)
	file.close()


func _record_status(text: String) -> void:
	_statuses.append(text)


static func _res(result: Dictionary) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.result = result
	envelope.error = {}
	envelope.blobs = {}
	return envelope


static func _source(source_id: String, source_name: String, provider_licence: String) -> Dictionary:
	return {
		"id": source_id, "kind": "terrain", "name": source_name, "format_id": "geotiff", "object_count": 4,
		"imported_at": "2026-12-07T10:00:00", "attribution": "", "licence": provider_licence,
	}


static func _provider_detail(source_id: String, provider_id: String) -> Dictionary:
	return {"id": source_id, "origin": {"type": "provider", "provider_id": provider_id, "query": {}, "sha256": []}}


## Makes the mirror's source list and their provenance the given ones, through the source seam (T-143).
func _sources_of(entries: Array, details: Dictionary) -> void:
	Session.set_source_request_override(func(method: String, params: Dictionary) -> IpcEnvelope:
		if method == "source.list":
			return _res({"sources": entries})
		return _res(details.get(String(params.get("source_id", "")), {})))
	await Session.fetch_sources()


# --- the server address in the user's settings ---------------------------------------------------------------------------

func test_the_default_server_is_the_public_overpass_api() -> void:
	assert_str(UserSettings.new().overpass_endpoint()).is_equal(DEFAULT_URL)


func test_a_kept_server_survives_a_save_and_reload() -> void:
	var path := _temp_path()
	var settings := UserSettings.new(path)
	settings.set_overpass_endpoint(MIRROR_URL)
	assert_bool(settings.save()).is_true()
	assert_str(UserSettings.new(path).overpass_endpoint()).is_equal(MIRROR_URL)


func test_an_empty_address_restores_the_default_server() -> void:
	var settings := UserSettings.new()
	settings.set_overpass_endpoint(MIRROR_URL)
	settings.set_overpass_endpoint("   ")
	assert_str(settings.overpass_endpoint()).is_equal(DEFAULT_URL)


func test_a_refused_address_is_ignored_and_the_kept_one_stays() -> void:
	var settings := UserSettings.new()
	settings.set_overpass_endpoint(MIRROR_URL)
	settings.set_overpass_endpoint(REFUSED_URL)
	assert_str(settings.overpass_endpoint()).is_equal(MIRROR_URL)


## The backend's gate, mirrored: https to any host, http to 127.0.0.1 alone, and no user information, fragment, space, quote or
## backslash. A refusal never repeats the address.
func test_the_address_rules_accept_https_and_loopback_http_only() -> void:
	for url in ["https://overpass-api.de/api/interpreter", "https://mirror.example.org:8443/x",
			"http://127.0.0.1/api/interpreter", "http://127.0.0.1:8080/api/interpreter"]:
		assert_str(UserSettings.overpass_refusal(url)).append_failure_message("refused %s" % url).is_empty()
	for url in ["http://overpass-api.de/api/interpreter", "http://localhost:8080/api/interpreter",
			"http://127.0.0.2/api/interpreter", "http://127.0.0.1.evil.example/api/interpreter",
			"ftp://mirror.example.org/x", "https:///api",
			"https://user:secret@mirror.example.org/api", "https://mirror.example.org/api#part",
			"https://mirror.example.org/a b", "https://mirror.example.org/a\"b", "https://mirror.example.org/a\\b",
			"https://mirror.example.org/" + "x".repeat(2100)]:
		var reason := UserSettings.overpass_refusal(url)
		assert_bool(not reason.is_empty()).append_failure_message("accepted %s" % url.left(40)).is_true()
		assert_bool(reason.contains("secret") or reason.contains("mirror.example.org") or reason.contains("overpass-api.de")).is_false()


func test_a_damaged_or_refused_overpass_line_falls_back_to_the_default() -> void:
	var path := _temp_path()
	_write_raw(path, "[overpass]\nendpoint = \"http://overpass-api.de/api/interpreter\"\n")
	assert_str(UserSettings.new(path).overpass_endpoint()).is_equal(DEFAULT_URL)
	_write_raw(path, "[overpass]\nendpoint = nope\n")
	assert_str(UserSettings.new(path).overpass_endpoint()).is_equal(DEFAULT_URL)
	_write_raw(path, "[overpass]\nendpoint = \"%s\"\n" % MIRROR_URL)
	assert_str(UserSettings.new(path).overpass_endpoint()).is_equal(MIRROR_URL)


func test_the_changed_signal_fires_once_per_real_change_of_the_server() -> void:
	var settings := UserSettings.new()
	var count := [0]
	settings.changed.connect(func() -> void: count[0] += 1)
	settings.set_overpass_endpoint(DEFAULT_URL)
	settings.set_overpass_endpoint(MIRROR_URL)
	settings.set_overpass_endpoint(MIRROR_URL)
	assert_int(count[0]).is_equal(1)


func test_a_memory_only_settings_object_saves_nothing_and_keeps_the_server() -> void:
	var settings := UserSettings.new()
	settings.set_overpass_endpoint(MIRROR_URL)
	assert_bool(settings.save()).is_false()
	assert_str(settings.overpass_endpoint()).is_equal(MIRROR_URL)


# --- the Settings block, typed, kept and reset with key presses ----------------------------------------------------------

func _settle() -> void:
	await get_tree().process_frame
	await get_tree().process_frame


## One key press and release, pushed into the window of `control`, the way the keyboard delivers them.
func _key(control: Node, keycode: Key, unicode: int = 0) -> void:
	var press := InputEventKey.new()
	press.keycode = keycode
	press.physical_keycode = keycode
	press.unicode = unicode
	press.pressed = true
	control.get_viewport().push_input(press)
	var release := press.duplicate() as InputEventKey
	release.pressed = false
	control.get_viewport().push_input(release)
	await _settle()


## Types `text` into `field`, which takes the focus first, one character at a time as the keyboard sends them.
func _type_into(field: LineEdit, text: String) -> void:
	field.grab_focus()
	await _settle()
	for character in text:
		await _key(field, KEY_NONE, character.unicode_at(0))


## The Settings dialog in a window of `size_px`, showing the default server, and laid out.
func _settings_dialog(size_px: Vector2i) -> SettingsDialog:
	var dialog := SettingsDialog.new()
	add_child(dialog)
	auto_free(dialog)
	dialog.size = size_px
	dialog.popup_centered(size_px)
	dialog.show_overpass(DEFAULT_URL)
	await _settle()
	return dialog


func _body_of(dialog: SettingsDialog) -> ScrollContainer:
	return dialog.find_child("SettingsBody", true, false) as ScrollContainer


func test_the_settings_dialog_shows_the_kept_server() -> void:
	var dialog := await _settings_dialog(Vector2i(1600, 900))
	dialog.show_overpass(MIRROR_URL)
	assert_str(dialog.overpass_field().text).is_equal(MIRROR_URL)
	assert_bool(dialog.overpass_refusal_label().visible).is_false()


func test_a_typed_server_is_kept_on_enter_and_reported_once() -> void:
	var dialog := await _settings_dialog(Vector2i(1600, 900))
	var reported := []
	dialog.overpass_endpoint_changed.connect(func(endpoint: String) -> void: reported.append(endpoint))
	var field := dialog.overpass_field()
	field.grab_focus()
	await _settle()
	field.select_all()
	await _type_into(field, MIRROR_URL)
	assert_str(field.text).is_equal(MIRROR_URL)
	assert_int(reported.size()).is_equal(0)
	await _key(field, KEY_ENTER)
	assert_int(reported.size()).is_equal(1)
	assert_str(String(reported[0])).is_equal(MIRROR_URL)


## T-154 C fix 2, item 3: a refused address keeps the field editable, so a retyped good address is accepted by real keys.
func test_a_refused_address_is_retyped_on_the_same_field_and_then_accepted() -> void:
	var dialog := await _settings_dialog(Vector2i(1600, 900))
	var reported := []
	dialog.overpass_endpoint_changed.connect(func(endpoint: String) -> void: reported.append(endpoint))
	var field := dialog.overpass_field()
	field.grab_focus()
	await _settle()
	field.select_all()
	await _type_into(field, REFUSED_URL)
	await _key(field, KEY_ENTER)
	assert_int(reported.size()).is_equal(0)
	assert_bool(dialog.overpass_refusal_label().visible).is_true()
	assert_bool(field.has_focus()).append_failure_message("Enter released the field after a refusal").is_true()
	field.select_all()
	await _type_into(field, MIRROR_URL)
	await _key(field, KEY_ENTER)
	assert_int(reported.size()).is_equal(1)
	assert_str(String(reported[0]) if reported.size() > 0 else "").is_equal(MIRROR_URL)
	assert_bool(dialog.overpass_refusal_label().visible).is_false()


func test_a_refused_server_is_not_kept_and_is_said_under_the_field_without_the_address() -> void:
	var dialog := await _settings_dialog(Vector2i(1600, 900))
	var reported := []
	dialog.overpass_endpoint_changed.connect(func(endpoint: String) -> void: reported.append(endpoint))
	var field := dialog.overpass_field()
	field.grab_focus()
	await _settle()
	field.select_all()
	await _type_into(field, REFUSED_URL)
	await _key(field, KEY_ENTER)
	assert_int(reported.size()).is_equal(0)
	var refusal := dialog.overpass_refusal_label()
	assert_bool(refusal.visible).is_true()
	assert_bool(refusal.text.contains("overpass-api.de")).is_false()
	assert_float(refusal.get_global_position().y).is_greater_equal(field.get_global_position().y + field.size.y - 1.0)


## The user scrolls the block down, then presses Enter on a refused address that is out of view: the refusal is scrolled into
## the view, inside the scroll rectangle of the block (at a window of 1280 by 680 and of 1600 by 900).
func _refusal_is_scrolled_into_view(size_px: Vector2i) -> void:
	var dialog := await _settings_dialog(size_px)
	var body := _body_of(dialog)
	var field := dialog.overpass_field()
	field.grab_focus()
	await _settle()
	field.select_all()
	await _type_into(field, REFUSED_URL)
	# The user scrolls the block up to its top, away from the field, which keeps the focus. The scroll range settles over a
	# few frames, so the top is asked for on each.
	for frame in 10:
		body.scroll_vertical = 0
		await get_tree().process_frame
	assert_bool(body.get_global_rect().encloses(field.get_global_rect())) \
		.append_failure_message("the field is still in view at the top of the block").is_false()
	await _key(field, KEY_ENTER)
	await _settle()
	var refusal := dialog.overpass_refusal_label()
	assert_bool(refusal.visible).is_true()
	assert_bool(body.get_global_rect().encloses(refusal.get_global_rect())) \
		.append_failure_message("the refusal is outside the scroll view at %s" % size_px).is_true()


func test_a_refusal_is_scrolled_into_view_at_1280_by_680() -> void:
	await _refusal_is_scrolled_into_view(Vector2i(1280, 680))


func test_a_refusal_is_scrolled_into_view_at_1600_by_900() -> void:
	await _refusal_is_scrolled_into_view(Vector2i(1600, 900))


func test_leaving_the_field_keeps_a_usable_server() -> void:
	var dialog := await _settings_dialog(Vector2i(1600, 900))
	var reported := []
	dialog.overpass_endpoint_changed.connect(func(endpoint: String) -> void: reported.append(endpoint))
	var field := dialog.overpass_field()
	field.grab_focus()
	await _settle()
	field.select_all()
	await _type_into(field, MIRROR_URL)
	assert_int(reported.size()).is_equal(0)
	var reset := dialog.find_child("OverpassReset", true, false) as Button
	reset.grab_focus()
	await _settle()
	assert_int(reported.size()).is_equal(1)
	assert_str(String(reported[0])).is_equal(MIRROR_URL)


func test_reset_restores_the_default_server_by_keyboard_and_keeps_it() -> void:
	var dialog := await _settings_dialog(Vector2i(1600, 900))
	var reported := []
	dialog.overpass_endpoint_changed.connect(func(endpoint: String) -> void: reported.append(endpoint))
	dialog.show_overpass(MIRROR_URL)
	var reset := dialog.find_child("OverpassReset", true, false) as Button
	assert_object(reset).is_not_null()
	reset.grab_focus()
	await _settle()
	await _key(reset, KEY_SPACE)
	assert_str(dialog.overpass_field().text).is_equal(DEFAULT_URL)
	assert_int(reported.size()).is_equal(1)
	assert_str(String(reported[0])).is_equal(DEFAULT_URL)


func test_the_block_says_the_public_server_is_shared_and_where_a_kept_address_lives() -> void:
	var dialog := await _settings_dialog(Vector2i(1600, 900))
	var shared := false
	var kept := false
	for label in dialog.find_children("*", "Label", true, false):
		var text := (label as Label).text
		shared = shared or text.contains("shared by everyone")
		kept = kept or text == "Kept in this computer's settings, never in a project. A key in the address is stored as typed."
	assert_bool(shared).is_true()
	assert_bool(kept).is_true()


# --- the ODbL note, once per session, in its own message dialog ---------------------------------------------------------

func test_a_project_without_an_osm_source_is_not_due_the_note() -> void:
	await _sources_of([_source("src-dmr", "DMR", "CC BY 4.0")], {"src-dmr": _provider_detail("src-dmr", "cuzk-dmr5g")})
	var due := await Session.odbl_note_due()
	assert_bool(due).is_false()
	due = await Session.odbl_note_due()
	assert_bool(due).is_false()


func test_an_osm_source_makes_the_note_due_once_per_session() -> void:
	await _sources_of([_source("src-osm", "Lakes", "ODbL 1.0")], {"src-osm": _provider_detail("src-osm", "osm-overpass")})
	var first := await Session.odbl_note_due()
	var second := await Session.odbl_note_due()
	assert_bool(first).is_true()
	assert_bool(second).is_false()
	assert_str(Session.odbl_note()).is_equal("This project holds OpenStreetMap data (ODbL 1.0): if you share it, that part stays under the ODbL.")


## T-154 C fix 2, nit 8: two calls started together cannot both claim the note. The first call awaits the source's
## provenance, so the second one starts while the first is still checking.
func test_two_overlapping_calls_give_the_note_to_one_of_them() -> void:
	await _sources_of([_source("src-osm", "Lakes", "ODbL 1.0")], {"src-osm": _provider_detail("src-osm", "osm-overpass")})
	var nested: Array = [null]
	var asked: Array = [0]
	# The first call is still awaiting its provenance answer when the second one starts from inside this override.
	Session.set_source_request_override(func(_method: String, _params: Dictionary) -> IpcEnvelope:
		asked[0] += 1
		if asked[0] == 1:
			nested[0] = await Session.odbl_note_due()
		return _res(_provider_detail("src-osm", "osm-overpass")))
	var first_due := await Session.odbl_note_due()
	assert_bool(first_due).is_true()
	assert_bool(nested[0]).is_false()
	assert_bool(await Session.odbl_note_due()).is_false()
	assert_str(Session.odbl_note()).is_equal("This project holds OpenStreetMap data (ODbL 1.0): if you share it, that part stays under the ODbL.")


func test_a_project_that_gains_an_osm_source_is_not_marked_before_it_has_one() -> void:
	await _sources_of([_source("src-dmr", "DMR", "CC BY 4.0")], {"src-dmr": _provider_detail("src-dmr", "cuzk-dmr5g")})
	var before := await Session.odbl_note_due()
	await _sources_of([_source("src-osm", "Lakes", "ODbL 1.0")], {"src-osm": _provider_detail("src-osm", "osm-overpass")})
	var after := await Session.odbl_note_due()
	assert_bool(before).is_false()
	assert_bool(after).is_true()


func _files_with(path: String) -> ProjectFiles:
	var host := Node.new()
	add_child(host)
	auto_free(host)
	var files := ProjectFiles.new()
	files.setup(host)
	files.set_request_override(func(method: String, _params: Dictionary, _timeout_sec: float = 0.0) -> IpcEnvelope:
		if method == "project.save":
			return _res({"project_id": "p-1", "name": "Kralupy", "path": path, "dirty": false, "alignments": []})
		return _res({}))
	return files


func test_a_save_of_a_project_with_an_osm_source_gives_the_note_in_its_dialog_once() -> void:
	Session.set_project_info({"project_id": "p-1", "name": "Kralupy", "path": ABSOLUTE_PROJECT, "dirty": true, "alignments": []})
	await _sources_of([_source("src-osm", "Lakes", "ODbL 1.0")], {"src-osm": _provider_detail("src-osm", "osm-overpass")})
	var files := _files_with(ABSOLUTE_PROJECT)
	EventBus.status_message.connect(_record_status)
	await files.save_project()
	assert_str(_statuses[-1]).is_equal("Saved Kralupy")
	var notice := files.odbl_dialog()
	assert_str(notice.title).is_equal("OpenStreetMap data")
	assert_str(notice.dialog_text).is_equal("This project holds OpenStreetMap data (ODbL 1.0): if you share it, that part stays under the ODbL.")
	assert_bool(notice.visible).is_true()
	notice.hide()
	await files.save_project()
	assert_str(_statuses[-1]).is_equal("Saved Kralupy")
	assert_bool(notice.visible).is_false()


## T-154 C fix 2 (real input): a mouse click, pushed into the note's window at the centre of its OK button, closes it.
func test_a_mouse_click_on_the_odbl_note_ok_closes_it() -> void:
	var files := _files_with(ABSOLUTE_PROJECT)
	await files.show_odbl_notice("This project holds OpenStreetMap data (ODbL 1.0): if you share it, that part stays under the ODbL.")
	var notice := files.odbl_dialog()
	assert_bool(notice.visible).is_true()
	var where := notice.get_ok_button().get_global_rect().get_center()
	var root_where := notice.position + Vector2i(where)
	var press := InputEventMouseButton.new()
	press.button_index = MOUSE_BUTTON_LEFT
	press.pressed = true
	press.position = Vector2(root_where)
	press.global_position = Vector2(root_where)
	press.button_mask = MOUSE_BUTTON_MASK_LEFT
	get_tree().root.push_input(press)
	await _settle()
	var release := press.duplicate() as InputEventMouseButton
	release.pressed = false
	release.button_mask = 0
	get_tree().root.push_input(release)
	await _settle()
	assert_bool(notice.visible).is_false()


## T-154 C fix 2 (real input): Escape, pressed as a key, closes the note.
func test_escape_closes_the_odbl_note() -> void:
	var files := _files_with(ABSOLUTE_PROJECT)
	await files.show_odbl_notice("This project holds OpenStreetMap data (ODbL 1.0): if you share it, that part stays under the ODbL.")
	var notice := files.odbl_dialog()
	assert_bool(notice.visible).is_true()
	# The key goes to the root viewport: a dialog that is not focused in a headless run takes no key from its own window.
	var press := InputEventKey.new()
	press.keycode = KEY_ESCAPE
	press.physical_keycode = KEY_ESCAPE
	press.pressed = true
	get_tree().root.push_input(press)
	await _settle()
	assert_bool(notice.visible).is_false()


# --- the shell's wiring --------------------------------------------------------------------------------------------------

func _make_shell() -> UiShell:
	var host := Control.new()
	host.set_anchors_preset(Control.PRESET_TOP_LEFT)
	host.size = Vector2(1600.0, 900.0)
	add_child(host)
	auto_free(host)
	var shell := (load("res://addons/coypu_shell/ui/shell/ui_shell.tscn") as PackedScene).instantiate() as UiShell
	host.add_child(shell)
	await get_tree().process_frame
	return shell


func test_the_shell_keeps_a_server_the_settings_dialog_reports() -> void:
	var shell := await _make_shell()
	var path := _temp_path()
	shell.use_settings(UserSettings.new(path))
	await get_tree().process_frame
	shell.settings_dialog().overpass_endpoint_changed.emit(MIRROR_URL)
	assert_str(shell.settings().overpass_endpoint()).is_equal(MIRROR_URL)
	assert_str(UserSettings.new(path).overpass_endpoint()).is_equal(MIRROR_URL)


func test_an_export_of_a_project_with_an_osm_source_gives_the_note_in_its_dialog_not_the_status_line() -> void:
	var shell := await _make_shell()
	await _sources_of([_source("src-osm", "Lakes", "ODbL 1.0")], {"src-osm": _provider_detail("src-osm", "osm-overpass")})
	shell.export_dialog().exported.emit({}, "Exported Kralupy")
	await _settle()
	assert_str(shell.status_message_text()).is_equal("Exported Kralupy")
	assert_bool(shell.project_files().odbl_dialog().visible).is_true()
	assert_str(shell.project_files().odbl_dialog().dialog_text).is_equal("This project holds OpenStreetMap data (ODbL 1.0): if you share it, that part stays under the ODbL.")
	shell.project_files().odbl_dialog().hide()
	shell.export_dialog().exported.emit({}, "Exported Kralupy")
	await _settle()
	assert_str(shell.status_message_text()).is_equal("Exported Kralupy")
	assert_bool(shell.project_files().odbl_dialog().visible).is_false()


## An edit after a save clears the "Saved <name>" line (review item 8), so the line never outlives the change it reports.
func test_an_edit_after_a_save_clears_the_saved_line() -> void:
	var shell := await _make_shell()
	Session.set_project_state({"project_id": "p-1", "name": "Kralupy", "path": ABSOLUTE_PROJECT, "dirty": false})
	shell.show_message("Saved Kralupy")
	Session.set_project_state({"project_id": "p-1", "name": "Kralupy", "path": ABSOLUTE_PROJECT, "dirty": true})
	assert_str(shell.status_message_text()).is_empty()

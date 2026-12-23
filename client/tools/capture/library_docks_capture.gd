class_name LibraryDocksCapture
extends RefCounted
## The capture of the library's titles and the docks (T-289, scenario key `library_docks`): the library page with the items by their Czech
## titles, the Equip tab, the issue list with the details of a selected issue, the date for rules in the settings, and the Offline tab.

const CHECK := "library_docks"
const LEAST_ROWS := 6

var _driver: Node
var _main: Node
var _shell: UiShell


func _init(driver: Node, main: Node, shell: UiShell) -> void:
	_driver = driver
	_main = main
	_shell = shell


## Coroutine. Runs the block `{pack, group, radius_min_m}`.
func run(block: Dictionary) -> void:
	var design := await _driver._open_first_design(_main.alignment_editor(), CHECK) as String
	if design.is_empty():
		return
	_main.alignment_editor().leave()
	Session.selection().clear()
	_shell.apply_preset(&"engineering")
	_shell.set_chrome_visible(true)
	await _library(block)
	await _issues(float(block["radius_min_m"]))
	await _settings()
	await _output()


## Coroutine. The bundled pack in the library, by its Czech titles, and the two tabs of the ribbon.
func _library(block: Dictionary) -> void:
	var library: LibraryEditor = _main.library_editor()
	var ribbon := _shell.ribbon()
	ribbon.set_active_tab(Ribbon.TAB_MODEL)
	library.on_command(Ribbon.CMD_IMPORT_PACK)
	var dialog := library.pack_dialog()
	await dialog.refresh_bundled()
	for index in dialog.bundled_packs().size():
		if String((dialog.bundled_packs()[index] as Dictionary).get("name", "")) == String(block["pack"]):
			await dialog.choose_bundled(index)
	await dialog.import_pack()
	dialog.hide()
	await library.refresh_catalogue()
	var before := TranslationServer.get_locale()
	TranslationServer.set_locale("cs")
	library.show_panel(true)
	library.catalogue().set_group(String(block["group"]))
	await _driver._wait_until(func() -> bool: return library.catalogue().filtered().all(func(entry: Dictionary) -> bool:
		return library.thumbnails().cached(entry) != null), 60.0)
	await _driver._frames(20)
	var raw := library.catalogue().filtered().filter(func(entry: Dictionary) -> bool: return not entry.get("title") is Dictionary)
	await _driver._shot_png("library_titles_cs_1280", CHECK)
	_driver._record_check(CHECK, "library_titles_cs_1280", raw.is_empty() and not library.catalogue().filtered().is_empty(),
		{"entries": library.catalogue().filtered().size(), "without_title": raw.size()})
	TranslationServer.set_locale(before)
	library.catalogue().set_group("")
	library.show_panel(false)
	ribbon.set_active_tab(Ribbon.TAB_EQUIP)
	await _driver._frames(10)
	var folded: Array = []
	for group: StringName in [Ribbon.CABLES_GROUP, Ribbon.SYSTEMS_GROUP]:
		if bool(ribbon.added_group(group).call(&"is_compact")):
			folded.append(String(group))
	await _driver._shot_png("equip_tab_1280", CHECK)
	_driver._record_check(CHECK, "equip_tab_1280", folded.is_empty(), {"folded": folded})


## Coroutine. The issues of a pack whose least radius is raised, with one of them selected.
func _issues(radius_min_m: float) -> void:
	var checks := _shell.checks()
	checks.set_auto_run_delay(-1.0)
	_shell.ribbon().set_active_tab(Ribbon.TAB_REVIEW)
	var path := ProjectSettings.globalize_path("res://").path_join(CaptureDriver._EXAMPLE_PACK_PATH).simplify_path()
	var text := FileAccess.get_file_as_string(path).replace("name: example heavy rail", "name: capture raised radius")
	for radius: String in ["radius.min: 250 m", "radius.min: 500 m", "radius.min: 1000 m"]:
		text = text.replace(radius, "radius.min: %d m" % int(round(radius_min_m)))
	await checks.import_pack(text, ChecksSession.DEFAULT_MODE)
	var ran := await checks.run_checks()
	if ran == null or ran.type != "res":
		_driver._errors.append("library_docks: the checks did not run")
		return
	await _driver._wait_until(func() -> bool: return not checks.is_stale(), 60.0)
	_shell.show_issue_list(true)
	await _driver._frames(10)
	var list := _shell.issue_list()
	list.select_row(mini(8, list.shown().size() - 1))
	await _driver._frames(20)
	var tree := list.tree()
	var rows := 0
	for item in tree.get_root().get_children():
		var area := tree.get_item_area_rect(item, 0)
		if area.position.y >= 0.0 and area.end.y <= tree.size.y:
			rows += 1
	await _driver._shot_png("issue_list_1280", CHECK)
	_driver._record_check(CHECK, "issue_list_1280", rows >= mini(LEAST_ROWS, list.shown().size()), {"rows": rows, "issues": list.shown().size()})
	_shell.show_issue_list(false)


## Coroutine. The date for rules in the settings.
func _settings() -> void:
	await _shell.checks().set_rules_date("2027-01-01")
	_shell.open_settings()
	var row := _shell.settings_dialog().rules_date_row()
	await _driver._frames(10)
	(_shell.settings_dialog().find_child("SettingsBody", true, false) as ScrollContainer).ensure_control_visible(row)
	await _driver._frames(10)
	await _driver._shot_png("rules_date_1280", CHECK)
	_driver._record_check(CHECK, "rules_date_1280", row.field().text == "2027-01-01", {"shown": row.field().text})
	_shell.settings_dialog().hide()


## Coroutine. The Offline tab of the Output panel.
func _output() -> void:
	var mode: OutputMode = _main.output_mode()
	_shell.ribbon().set_active_tab(Ribbon.TAB_ANIMATE)
	_shell.ribbon().button(Ribbon.CMD_OUTPUT).button_pressed = true
	await _driver._frames(2)
	mode.show_tab(OutputMode.TAB_OFFLINE)
	await _driver._wait_until(func() -> bool: return mode.offline().has_status(), 30.0)
	await _driver._frames(20)
	await _driver._shot_png("output_offline_1280", CHECK)
	_driver._record_check(CHECK, "output_offline_1280", mode.visible, {"program": mode.offline().blender_path_text().get_file()})

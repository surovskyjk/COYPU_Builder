extends GdUnitTestSuite
## T-352: the command field in the shell: its keys, its focus, and what a choice does.

const _SHELL_SCENE := "res://addons/coypu_shell/ui/shell/ui_shell.tscn"
const _TRACK := "command_field_track"

var _commands: Array[StringName] = []
var _stations: Array = []


func before_test() -> void:
	Session.set_project_info({"project_id": "p-command", "name": "Line", "path": null, "dirty": false})
	Session.set_import_coypu_result({"alignments": [{"alignment_id": _TRACK, "name": "Kolej úvratě", "mode": "heavy_rail", "length": 5000.0,
		"station_start": 1000.0, "station_end": 6000.0}], "runs": []})
	Session.layers().define("track", "Track")
	_commands.clear()
	_stations.clear()


func after_test() -> void:
	Session.selection().clear()
	Session.layers().undefine("track")
	Session.set_import_coypu_result({"alignments": [], "runs": []})
	Session.set_project_info({})


func _make_shell() -> UiShell:
	get_window().size = Vector2i(1280, 720)
	var host := Control.new()
	host.size = Vector2(1280, 720)
	add_child(host)
	auto_free(host)
	var shell := (load(_SHELL_SCENE) as PackedScene).instantiate() as UiShell
	host.add_child(shell)
	await _settle()
	shell.ribbon().set_project_open(true)
	shell.ribbon().command_invoked.connect(func(id: StringName) -> void: _commands.append(id))
	shell.command_field().station_asked.connect(func(id: String, at: float) -> void: _stations.append([id, at]))
	return shell


func _settle() -> void:
	for _frame in 4:
		await get_tree().process_frame


func _press(code: Key, ctrl := false) -> void:
	for down: bool in [true, false]:
		var event := InputEventKey.new()
		event.keycode = code
		event.physical_keycode = code
		event.ctrl_pressed = ctrl
		event.pressed = down
		get_viewport().push_input(event)
	await get_tree().process_frame


func _click(at: Vector2) -> void:
	for down: bool in [true, false]:
		var event := InputEventMouseButton.new()
		event.button_index = MOUSE_BUTTON_LEFT
		event.position = at
		event.global_position = at
		event.pressed = down
		get_viewport().push_input(event)
	await get_tree().process_frame


## Types `text` with the keys, in place of what is there.
func _type(field: CommandField, text: String) -> void:
	field.text_field().select_all()
	for letter in text:
		var event := InputEventKey.new()
		event.unicode = letter.unicode_at(0)
		event.pressed = true
		get_viewport().push_input(event)
	await get_tree().process_frame
	assert_str(field.text_field().text).is_equal(text)


func test_ctrl_k_opens_it_and_two_escapes_give_the_focus_back() -> void:
	var shell := await _make_shell()
	var field := shell.command_field()
	shell.focus_regions().focus(&"view")
	var before := get_viewport().gui_get_focus_owner()
	await _press(KEY_K, true)
	assert_bool(field.is_open()).is_true()
	assert_object(get_viewport().gui_get_focus_owner()).is_same(field.text_field())
	await _type(field, "ifc")
	assert_array(Array(field.names())).is_not_empty()
	await _press(KEY_TAB)
	assert_object(get_viewport().gui_get_focus_owner()).is_same(field.text_field())
	await _press(KEY_ESCAPE)
	assert_bool(field.is_open()).is_true()
	assert_str(field.text_field().text).is_empty()
	await _press(KEY_ESCAPE)
	assert_bool(field.is_open()).is_false()
	assert_object(get_viewport().gui_get_focus_owner()).is_same(before)


func test_it_opens_from_a_text_field_and_a_click_beside_it_closes_it() -> void:
	var shell := await _make_shell()
	var field := shell.command_field()
	var other := LineEdit.new()
	shell.add_child(other)
	other.grab_focus()
	await _press(KEY_K, true)
	assert_bool(field.is_open()).is_true()
	await _click(Vector2(600.0, 400.0))
	assert_bool(field.is_open()).is_false()
	other.free()


func test_the_header_has_the_field_and_the_sandbox_style_opens_it_without() -> void:
	var shell := await _make_shell()
	var field := shell.command_field()
	shell.apply_preset(UiPreset.ENGINEERING)
	await _settle()
	var button := shell.ribbon().search_button()
	assert_bool(shell.get_global_rect().encloses(button.get_global_rect())).is_true()
	await _click(button.get_global_rect().get_center())
	assert_bool(field.is_open()).is_true()
	assert_bool(shell.get_global_rect().encloses(field.get_global_rect())).is_true()
	field.close()
	shell.apply_preset(UiPreset.SANDBOX)
	await _settle()
	assert_bool(button.is_visible_in_tree()).is_false()
	await _press(KEY_K, true)
	await _settle()
	assert_bool(field.is_open()).is_true()
	assert_bool(shell.get_global_rect().encloses(field.get_global_rect())).is_true()
	field.close()


func test_the_arrows_choose_and_enter_runs_the_command() -> void:
	var shell := await _make_shell()
	var field := shell.command_field()
	await _press(KEY_K, true)
	await _type(field, "new")
	assert_str(field.names()[0]).is_equal("New")
	await _press(KEY_DOWN)
	assert_int(field.current_index()).is_equal(1)
	await _press(KEY_UP)
	await _press(KEY_ENTER)
	assert_bool(field.is_open()).is_false()
	assert_array(_commands).contains([Ribbon.CMD_FILE_NEW])


func test_a_command_that_is_off_stays_and_says_why() -> void:
	var shell := await _make_shell()
	var field := shell.command_field()
	shell.ribbon().set_project_open(false)
	await _press(KEY_K, true)
	await _type(field, "glTF")
	assert_str(field.note_text()).is_equal(Ribbon.no_project_text())
	await _press(KEY_ENTER)
	assert_bool(field.is_open()).is_true()
	assert_array(_commands).is_empty()
	field.close()


## Every command of the ribbon is found once, and the place names its tab.
func test_every_command_is_listed_once_with_its_place() -> void:
	var shell := await _make_shell()
	var listed := shell.ribbon().findable()
	var places := {}
	for entry in listed:
		var key := "%s|%s" % [entry["name"], entry["where"]]
		assert_bool(places.has(key)).append_failure_message(key).is_false()
		places[key] = true
	assert_array(places.keys()).contains(["Save As…|Project › Save", "Export IFC…|Model › IFC", "Orbit|3D view", "Wireframe|3D view › View"])


func test_an_object_is_found_without_accents_and_is_selected() -> void:
	var shell := await _make_shell()
	var field := shell.command_field()
	await _press(KEY_K, true)
	await _type(field, "uvrate")
	assert_array(Array(field.names())).is_equal(["Kolej úvratě"])
	await _press(KEY_ENTER)
	assert_str(Session.selection().id()).is_equal(_TRACK)
	assert_array(_stations).is_equal([[_TRACK, 1000.0]])


func test_a_kilometre_goes_to_the_shown_track_and_one_outside_says_so() -> void:
	var shell := await _make_shell()
	var field := shell.command_field()
	shell.shown_track = func() -> String: return _TRACK
	await _press(KEY_K, true)
	await _type(field, "km 9")
	assert_str(field.names()[0]).is_equal("km 9.000")
	assert_str(field.note_text()).contains("km 1.000").contains("km 6.000")
	await _type(field, "2.5")
	await _press(KEY_ENTER)
	assert_array(_stations).is_equal([[_TRACK, 2500.0]])


## A tool that is on ends with Esc. While the field is open, Esc is the field's.
class _Tool extends Node:
	var ended := 0

	func _input(event: InputEvent) -> void:
		var key := event as InputEventKey
		if key != null and key.pressed and key.keycode == KEY_ESCAPE:
			ended += 1


func test_escape_does_not_reach_a_tool_while_the_field_is_open() -> void:
	var shell := await _make_shell()
	var tool := _Tool.new()
	shell.add_child(tool)
	await _press(KEY_K, true)
	await _press(KEY_ESCAPE)
	assert_bool(shell.command_field().is_open()).is_false()
	assert_int(tool.ended).is_equal(0)
	await get_tree().process_frame
	await _press(KEY_ESCAPE)
	assert_int(tool.ended).is_equal(1)


func test_a_stop_of_the_run_is_found_and_shown_in_the_3d_view() -> void:
	var shell := await _make_shell()
	var field := shell.command_field()
	field._stops = func() -> Array[Dictionary]: return [{"name": "Úžice", "station": 2300.0, "alignment_id": _TRACK}]
	var page := Control.new()
	shell.add_view_page(&"test_page", page)
	shell.show_view_page(&"test_page")
	await _press(KEY_K, true)
	await _type(field, "uzi")
	await _press(KEY_ENTER)
	assert_array(_stations).is_equal([[_TRACK, 2300.0]])
	assert_str(String(shell.shown_view_page())).is_equal(String(UiShell.WORLD_PAGE))


func test_the_reason_of_a_command_that_is_off_is_never_its_description() -> void:
	var shell := await _make_shell()
	shell.ribbon().set_command_enabled(Ribbon.CMD_JUNCTION_TURNOUT, false)
	for entry in shell.ribbon().findable():
		if entry.has("reason"):
			assert_str(entry["reason"]).append_failure_message(entry["name"]).is_not_empty()
		if entry["name"] == "Turnout":
			assert_str(entry["reason"]).is_equal("This cannot be done just now.")

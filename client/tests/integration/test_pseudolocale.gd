extends GdUnitTestSuite
## T-168 Part A, contract 5 and acceptance 2: with Godot's pseudolocalisation on, the shell's panels and dialogs show no
## untranslated visible text. Every walk starts from a project of its own: `project.new`, and for the Inspector case the
## Kralupy LandXML imported through `import.landxml` and its alignment selected. Nothing an earlier test left behind is shown.
## The walk checks every visible Label, Button (CheckBox and OptionButton included), TabContainer tab title, window title,
## PopupMenu item and top-level Layers row. A text passes when it is empty, holds no letters (a number or a symbol), or is a
## pseudolocalised string (bracketed). Data names are excluded by where they are shown, not by their text: the Layers rows
## under a group heading (a source's own name), and the Inspector's heading and name field (the selected object's name).

const _SHELL_SCENE := "res://addons/coypu_shell/ui/shell/ui_shell.tscn"
const _LANDXML := "../backend/tests/fixtures/kralupy/kralupy_neratovice_092.xml"
const _CRS := "EPSG:5514"
const _REPLY_TIMEOUT_SEC := 90.0
const _POLL_STEP_SEC := 0.05

var _READY_TIMEOUT_SEC := IpcProcessSupervisor.startup_timeout_sec()


func before() -> void:
	Backend.start()
	assert_bool(await _await_ready()).is_true()


func after() -> void:
	Backend.shutdown()


func after_test() -> void:
	TranslationServer.set_pseudolocalization_enabled(false)
	TranslationServer.set_locale("en")
	Session.selection().clear()


func test_pseudolocale_is_off_until_it_is_switched_on() -> void:
	TranslationServer.set_pseudolocalization_enabled(false)
	assert_str(tr("Import data")).is_equal("Import data")


func test_translated_text_is_bracketed_and_longer_under_the_pseudolocale() -> void:
	TranslationServer.set_pseudolocalization_enabled(true)
	var shown := tr("Choose files to import")
	assert_bool(shown.begins_with("[")).is_true()
	assert_bool(shown.ends_with("]")).is_true()
	assert_bool(shown.length() > "Choose files to import".length()).is_true()


func test_format_placeholders_survive_the_pseudolocale() -> void:
	TranslationServer.set_pseudolocalization_enabled(true)
	var shown := tr("Save changes to %s?") % "survey.coypub"
	assert_bool(shown.contains("survey.coypub")).is_true()
	var counted := tr("%s items") % Fmt.count(2140, true)
	assert_bool(counted.contains("2 140")).is_true()


func test_the_shell_chrome_and_the_panels_show_no_untranslated_text() -> void:
	TranslationServer.set_pseudolocalization_enabled(true)
	assert_bool(await _open_clean_project()).is_true()
	var shell := await _shell()
	var found := _untranslated(shell, "shell", _data_nodes(shell.inspector_panel()))
	assert_array(found).append_failure_message("untranslated visible text: %s" % ", ".join(found)).is_empty()


func test_the_inspector_with_an_alignment_selected_shows_no_untranslated_text() -> void:
	TranslationServer.set_pseudolocalization_enabled(true)
	assert_bool(await _open_clean_project()).is_true()
	var imported := await Backend.request("import.landxml", {"path": _global(_LANDXML), "crs": _CRS}, _REPLY_TIMEOUT_SEC)
	assert_str(imported.type).append_failure_message("the Kralupy LandXML did not import: %s" % str(imported.error)).is_equal("res")
	assert_bool(await _refresh_project()).is_true()
	var alignments := Session.alignments()
	assert_int(alignments.size()).is_greater(0)
	if alignments.is_empty():
		return
	Session.selection().select(SelectionState.KIND_ALIGNMENT, String(alignments[0]["alignment_id"]))
	var shell := await _shell()
	await get_tree().process_frame
	assert_str(shell.inspector_panel().heading().text).append_failure_message("the Inspector shows no selected object").is_not_empty()
	var found := _untranslated(shell, "shell", _data_nodes(shell.inspector_panel()))
	assert_array(found).append_failure_message("untranslated visible text: %s" % ", ".join(found)).is_empty()


func test_the_settings_dialog_shows_no_untranslated_text() -> void:
	TranslationServer.set_pseudolocalization_enabled(true)
	assert_bool(await _open_clean_project()).is_true()
	var shell := await _shell()
	shell.open_settings()
	await get_tree().process_frame
	# Each language is offered under its own name, whichever is shown (T-307).
	var found := _untranslated(shell.settings_dialog(), "settings", [shell.settings_dialog().look_rows().segment(LookRows.LANGUAGE, &"system").get_parent()])
	assert_array(found).append_failure_message("untranslated visible text: %s" % ", ".join(found)).is_empty()


func test_the_import_dialog_first_page_shows_no_untranslated_text() -> void:
	TranslationServer.set_pseudolocalization_enabled(true)
	assert_bool(await _open_clean_project()).is_true()
	var shell := await _shell()
	shell.open_import_dialog()
	await get_tree().process_frame
	var found := _untranslated(shell.import_dialog(), "import", [])
	assert_array(found).append_failure_message("untranslated visible text: %s" % ", ".join(found)).is_empty()


## A new project from the backend, and the session given its state, as the client does on start.
func _open_clean_project() -> bool:
	var project := await Backend.request("project.new", {}, _REPLY_TIMEOUT_SEC)
	if project.type != "res":
		fail("project.new failed: %s" % str(project.error))
		return false
	return await _refresh_project()


func _refresh_project() -> bool:
	var got := await Backend.request("project.get", {}, _REPLY_TIMEOUT_SEC)
	if got.type != "res":
		fail("project.get failed: %s" % str(got.error))
		return false
	# The client's mirror of the last project holds sources and warnings that earlier test files left: clear them, so the walk
	# shows only this project.
	Session.set_data_sources([] as Array[Dictionary])
	Session.set_context_data_sources([] as Array[Dictionary])
	Session.replace_project(got.result, PackedStringArray())
	return true


func _shell() -> UiShell:
	var host := Control.new()
	host.set_anchors_preset(Control.PRESET_TOP_LEFT)
	host.size = Vector2(1600.0, 900.0)
	add_child(host)
	auto_free(host)
	var shell := (load(_SHELL_SCENE) as PackedScene).instantiate() as UiShell
	host.add_child(shell)
	await get_tree().process_frame
	await get_tree().process_frame
	return shell


## The Inspector's nodes that show the selected object's own name: its heading and its name field.
func _data_nodes(panel: InspectorPanel) -> Array:
	var nodes: Array = []
	if panel == null:
		return nodes
	if panel.heading() != null:
		nodes.append(panel.heading())
	# The name, and what the reader said of the file, which is kept with the alignment as the backend's sentences (F516).
	for field: StringName in [&"name", &"warnings"]:
		if panel.field(field) != null:
			nodes.append(panel.field(field))
	return nodes


func _untranslated(root: Node, where: String, skip: Array) -> Array[String]:
	var found: Array[String] = []
	if root == null:
		return found
	var stack: Array[Node] = [root]
	while not stack.is_empty():
		var node: Node = stack.pop_back()
		if node in skip:
			continue
		for child in node.get_children():
			stack.append(child)
		for text in _visible_texts(node):
			if _is_untranslated(text):
				found.append("%s: %s" % [where, text])
	return found


func _visible_texts(node: Node) -> Array[String]:
	var texts: Array[String] = []
	if node is Window and (node as Window).visible:
		texts.append(String((node as Window).title))
	if node is PopupMenu:
		for index in (node as PopupMenu).item_count:
			texts.append((node as PopupMenu).get_item_text(index))
	if not node is Control or not (node as Control).is_visible_in_tree():
		return texts
	if node is Label or node is BaseButton:
		texts.append(String(node.get("text")))
	if node is TabContainer:
		for index in (node as TabContainer).get_tab_count():
			texts.append((node as TabContainer).get_tab_title(index))
	if node is OptionButton:
		for index in (node as OptionButton).item_count:
			texts.append((node as OptionButton).get_item_text(index))
	if node is Tree:
		var root := (node as Tree).get_root()
		var group := root.get_first_child() if root != null else null
		while group != null:
			texts.append(group.get_text(0))
			group = group.get_next()
	return texts


## The units Fmt writes after a number (metres, kilometres, speeds, seconds, percent) and the station prefix are not translated
## (Contract 1), so a number with its unit is not text.
const _UNIT_PREFIXES: Array[String] = ["km ", "EPSG:"]
## The name of the application in the header is the same in every language.
const _PRODUCT_NAME: Array[String] = ["COYPU", "Builder"]
## A unit beside its value, and the symbols of quantities ([PropertyRow], T-350), are the same in every language too.
const _UNITS_AND_SYMBOLS: Array[String] = ["m", "mm", "m²", "s", "L", "R", "D", "b", "km", "v", "t", "km/h"]
const _UNIT_SUFFIXES: Array[String] = [" km/h", " m/s", " km", " m", " s", " %"]


func _is_untranslated(text: String) -> bool:
	if text in _PRODUCT_NAME or text in _UNITS_AND_SYMBOLS:
		return false
	if text.is_empty() or text.begins_with("["):
		return false
	var core := text
	for prefix in _UNIT_PREFIXES:
		if core.begins_with(prefix):
			core = core.trim_prefix(prefix)
			break
	for suffix in _UNIT_SUFFIXES:
		if core.ends_with(suffix):
			core = core.trim_suffix(suffix)
			break
	var has_letter := false
	for character in core:
		if character.to_lower() != character.to_upper():
			has_letter = true
			break
	return has_letter


func _await_ready() -> bool:
	var elapsed := 0.0
	while Backend.state() != Backend.State.READY and elapsed < _READY_TIMEOUT_SEC:
		await get_tree().create_timer(_POLL_STEP_SEC).timeout
		elapsed += _POLL_STEP_SEC
	return Backend.state() == Backend.State.READY


static func _global(relative: String) -> String:
	return ProjectSettings.globalize_path("res://").path_join(relative).simplify_path()

extends GdUnitTestSuite
## The Systems group of the Equip tab (T-198, acceptance criteria 5 and 6). One button per rule kind of `rule.list`; a kind whose rules all
## say `available: false` is disabled with the reason in its tooltip; the compact (Sandbox) ribbon shows one "Systems" menu button with
## the same kinds. With the group added, every tab fits: Engineering within 1256 px and Sandbox within 1280 px at 1280 px. The widths are
## printed for the report. The editor opens a kind's dialog only when `rule.list` says one of its rules is available.

const _SHELL_SCENE := "res://addons/coypu_shell/ui/shell/ui_shell.tscn"
const SHA_SIGNALS := "5151515151515151515151515151515151515151515151515151515151515151"
const SHA_CATENARY := "c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1"

var _signals_available := false
var _calls: Array = []


func before_test() -> void:
	_signals_available = false
	_calls.clear()


static func _rule(kind: String, sha: String, available: bool) -> Dictionary:
	return {"name": "example_" + kind, "kind": kind, "mode": "heavy_rail", "sha256": sha, "source": "builtin", "available": available,
		"places": {"signal": "signal_post"} if kind == "signals" else {"mast": "catenary_mast_assembly", "wire": "contact_wire"},
		"limits": [], "parameters": [{"name": "offset", "default": 2.0, "dimension": "length", "text": "2 m"}], "licence": "CC0-1.0",
		"attribution": "", "description": "An example."}


func _rules() -> Array:
	return [
		_rule("catenary", SHA_CATENARY, true),
		_rule("platform", SHA_CATENARY.replace("c", "d"), true),
		_rule("trolleybus", SHA_CATENARY.replace("c", "e"), true),
		_rule("signals", SHA_SIGNALS, _signals_available),
		_rule("crossing", SHA_CATENARY.replace("c", "f"), true),
		_rule("posts", SHA_CATENARY.replace("c", "a"), true),
		_rule("platform_furniture", SHA_CATENARY.replace("c", "9"), true),
		_rule("signs", SHA_CATENARY.replace("c", "b"), true),
	]


func _reply(result: Dictionary) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.result = result
	envelope.error = {}
	return envelope


## A fake backend: `rule.list` answers the example rules and a posts rule, signals available or not.
func _fake(method: String, params: Dictionary) -> IpcEnvelope:
	_calls.append({"method": method, "params": params.duplicate(true)})
	await get_tree().process_frame
	if method == "rule.list":
		return _reply({"rules": _rules()})
	return _reply({})


func _group() -> SystemsGroup:
	var group: SystemsGroup = auto_free(SystemsGroup.new())
	add_child(group)
	return group


func test_a_rule_that_is_out_of_date_shows_one_button_that_runs_them_all_again() -> void:
	var group := _group()
	group.set_outdated([{"name": "Signals 1", "outdated": []}, {"name": "Masts 1"}])
	assert_bool(group.rerun_button().visible).is_false()
	group.set_outdated([{"name": "Signals 1", "outdated": ["platform", "track"]}, {"name": "Masts 1", "outdated": []}])
	assert_bool(group.rerun_button().visible).is_true()
	assert_str(group.rerun_button().text).is_equal("Rerun (1)")
	assert_str(group.rerun_button().tooltip_text) \
			.contains("Signals 1: Out of date: a platform, a track beside it changed since the rule ran.").not_contains("Masts 1")
	var asked := [0]
	group.rerun_requested.connect(func() -> void: asked[0] += 1)
	group.rerun_button().pressed.emit()
	assert_int(asked[0]).is_equal(1)


func test_the_reply_of_a_rerun_is_told_with_what_was_refused() -> void:
	assert_str(SystemsText.rerun_summary([])).is_equal("No rule is out of date.")
	assert_str(SystemsText.rerun_summary([{"name": "A", "refused": ""}, {"name": "B", "refused": ""}])).is_equal("2 rules ran again.")
	assert_str(SystemsText.rerun_summary([{"name": "A", "refused": ""}, {"name": "B", "refused": "rule.inputs"}])) \
			.is_equal("1 rule ran again. Refused, their objects are kept: B.")


func test_each_kind_has_a_button_and_a_kind_without_an_available_rule_is_disabled_with_its_reason() -> void:
	var group := _group()
	group.set_rules(_rules())
	for kind in SystemsText.KINDS:
		assert_object(group.button(kind)).is_not_null()
		assert_str(group.button(kind).tooltip_text).contains(SystemsText.kind_title(kind)).contains(SystemsText.kind_tip(kind))
		if kind not in ["platform", "platform_furniture"]:
			assert_str(group.button(kind).text).is_equal(SystemsText.button_title(kind))
	for kind in ["catenary", "platform", "trolleybus", "crossing", "platform_furniture", "signs"]:
		assert_bool(group.button(kind).disabled).append_failure_message(kind).is_false()
		assert_str(group.reason(kind)).is_empty()
	assert_bool(group.button("signals").disabled).is_true()
	assert_str(group.reason("signals")).is_not_empty()
	assert_str(group.button("signals").tooltip_text).contains(group.reason("signals"))
	# A kind no rule serves is disabled too, with its own reason.
	group.set_rules([_rule("catenary", SHA_CATENARY, true)])
	assert_bool(group.button("crossing").disabled).is_true()
	assert_str(group.reason("crossing")).is_not_empty()
	group.set_rules(_rules())
	assert_str(group.reason("crossing")).is_empty()


func test_a_disabled_kind_is_not_chosen_and_an_enabled_one_is() -> void:
	var group := _group()
	group.set_rules(_rules())
	var chosen: Array = []
	group.kind_chosen.connect(func(kind: String) -> void: chosen.append(kind))
	group.button("signals").pressed.emit()
	group.button("catenary").pressed.emit()
	assert_array(chosen).is_equal(["catenary"])


func test_the_compact_group_is_one_menu_button_with_the_same_kinds() -> void:
	var group := _group()
	group.set_rules(_rules())
	group.set_compact(true)
	assert_bool(group.menu_button().visible).is_true()
	for kind in SystemsText.KINDS:
		assert_bool(group.button(kind).visible).is_false()
	var popup := group.menu_button().get_popup()
	assert_int(popup.item_count).is_equal(SystemsText.KINDS.size())
	for kind in SystemsText.KINDS:
		var index := group.menu_index(kind)
		assert_str(popup.get_item_text(index)).is_equal(SystemsText.kind_title(kind))
		assert_bool(popup.is_item_disabled(index)).append_failure_message(kind).is_equal(kind == "signals")
	assert_str(popup.get_item_tooltip(group.menu_index("signals"))).contains(group.reason("signals"))
	var chosen: Array = []
	group.kind_chosen.connect(func(kind: String) -> void: chosen.append(kind))
	popup.id_pressed.emit(popup.get_item_id(group.menu_index("platform")))
	assert_array(chosen).is_equal(["platform"])
	group.set_compact(false)
	assert_bool(group.menu_button().visible).is_false()
	assert_bool(group.button("catenary").visible).is_true()


## T-264 contract 1: the group has a Posts button; with no posts rule in the project it is disabled and says how to bring one in, and a
## posts rule enables it, in the compact menu too.
func test_posts_have_a_button_disabled_until_a_posts_rule_is_in_the_project() -> void:
	var group := _group()
	group.set_rules(_rules().filter(func(rule: Dictionary) -> bool: return rule["kind"] != "posts"))
	assert_str(group.button(SystemsText.POSTS).text).is_equal("Posts")
	assert_bool(group.button(SystemsText.POSTS).disabled).is_true()
	assert_str(group.reason(SystemsText.POSTS)).contains("Import pack")
	group.set_rules(_rules())
	assert_bool(group.button(SystemsText.POSTS).disabled).is_false()
	var chosen: Array = []
	group.kind_chosen.connect(func(kind: String) -> void: chosen.append(kind))
	group.button(SystemsText.POSTS).pressed.emit()
	assert_array(chosen).is_equal(["posts"])
	group.set_compact(true)
	var popup := group.menu_button().get_popup()
	assert_str(popup.get_item_text(group.menu_index(SystemsText.POSTS))).is_equal("Posts")
	assert_bool(popup.is_item_disabled(group.menu_index(SystemsText.POSTS))).is_false()


## T-286: Platform ▾ is a menu of the platform and its furniture, one button for both, and it is enabled while one of them is.
func test_the_platforms_button_is_a_menu_of_the_platform_and_its_furniture() -> void:
	var group := _group()
	group.set_rules(_rules())
	var button := group.button(SystemsText.PLATFORM) as MenuButton
	assert_object(button).is_not_null()
	assert_object(group.button(SystemsText.PLATFORM_FURNITURE)).is_same(button)
	assert_str(button.text).is_equal("Platform" + SystemsGroup.MENU_MARK)
	var popup := button.get_popup()
	assert_int(popup.item_count).is_equal(2)
	var chosen: Array = []
	group.kind_chosen.connect(func(kind: String) -> void: chosen.append(kind))
	for index in popup.item_count:
		popup.id_pressed.emit(popup.get_item_id(index))
	assert_array(chosen).is_equal(["platform", "platform_furniture"])
	group.set_rules([_rule("platform", SHA_CATENARY, true)])
	assert_bool(button.disabled).is_false()
	assert_bool(popup.is_item_disabled(0)).is_false()
	assert_bool(popup.is_item_disabled(1)).is_true()
	assert_str(popup.get_item_tooltip(1)).contains(group.reason(SystemsText.PLATFORM_FURNITURE))
	group.set_rules([])
	assert_bool(button.disabled).is_true()


## T-300: the messenger wire of a span has its own words, and the catenary rule's own parameters too.
func test_the_messenger_wire_and_the_catenary_parameters_have_words() -> void:
	assert_str(SystemsText.slot_title("messenger@d:2")).contains("2").not_contains("@")
	for parameter: String in ["system_height", "ground_drop"]:
		assert_str(SystemsText.parameter_title(parameter)).is_not_equal(parameter.capitalize())


## T-286: every parameter, slot and refusal of the furniture kind has its own words, and none shows a raw name.
func test_the_furniture_kind_has_words_for_its_parameters_slots_and_refusals() -> void:
	assert_str(SystemsText.kind_title(SystemsText.PLATFORM_FURNITURE)).is_equal("Platform furniture")
	assert_str(SystemsText.kind_tip(SystemsText.PLATFORM_FURNITURE)).is_not_empty()
	var names := ["edge_clearance", "end_margin"]
	for role: String in ["shelter", "light", "clock", "display", "bench", "bin"]:
		names.append_array([role + "_every", role + "_offset"])
		assert_str(SystemsText.slot_title(role + "@d:2")).contains("2").not_contains("@")
	for parameter: String in names:
		assert_str(SystemsText.parameter_title(parameter)).append_failure_message(parameter).is_not_equal(parameter.capitalize())
	var narrow := SystemsText.sentence("rule.platform_too_narrow", {"width": 3.0, "needed": 3.6})
	assert_str(narrow).contains(Fmt.length_m(3.0)).contains(Fmt.length_m(3.6))
	var designs := [{"alignment_id": "d1", "name": "Track 1"}]
	assert_str(SystemsText.sentence("rule.platform_missing", {"design": "d1"}, "", designs)).contains("Track 1")
	assert_str(RuleDialog.field_of("rule.platform_missing", {"design": "d1"})).is_equal(RuleDialog.FIELD_TRACKS)


## Criterion 5: while `rule.list` says signals are not available the editor opens no dialog; a faked `rule.list` that marks them
## available enables the button and opens the signals dialog.
func test_signals_open_their_dialog_only_when_the_rule_list_marks_them_available() -> void:
	var world: SubViewport = auto_free(SubViewport.new())
	add_child(world)
	var library: LibraryEditor = auto_free(LibraryEditor.new())
	add_child(library)
	library.setup(null, world, null)
	var editor: SystemsEditor = auto_free(SystemsEditor.new())
	add_child(editor)
	editor.setup(null, world, null, library)
	editor.set_request_override(Callable(self, "_fake"))
	editor.set_designs_override([{"alignment_id": "rail-1", "name": "Rail", "mode": "heavy_rail"}])
	await editor.refresh_rules()
	assert_bool(editor.group().is_kind_enabled("signals")).is_false()
	await editor.open_dialog("signals")
	assert_bool(editor.dialog().visible).is_false()
	_signals_available = true
	await editor.refresh_rules()
	assert_bool(editor.group().is_kind_enabled("signals")).is_true()
	assert_bool(editor.group().button("signals").disabled).is_false()
	await editor.open_dialog("signals")
	assert_bool(editor.dialog().visible).is_true()
	assert_str(editor.dialog().kind()).is_equal("signals")
	assert_str(String(editor.dialog().rule().get("sha256", ""))).is_equal(SHA_SIGNALS)
	editor.dialog().hide()


## Criterion 6: the Equip tab with the Systems group fits, and so does every other tab, in both presets at 1280 px.
func test_every_tab_with_the_systems_group_fits_both_presets_at_1280_px() -> void:
	var window_size := get_window().size
	get_window().size = Vector2i(1280, 720)
	var host := Control.new()
	host.set_anchors_preset(Control.PRESET_TOP_LEFT)
	host.size = Vector2(1280.0, 720.0)
	add_child(host)
	var shell := (load(_SHELL_SCENE) as PackedScene).instantiate() as UiShell
	host.add_child(shell)
	await get_tree().process_frame
	var ribbon := shell.ribbon()
	var group := SystemsGroup.new()
	group.set_rules(_rules())
	group.set_outdated([{"name": "Signals", "outdated": ["track"]}])  # the button for outdated rules is the widest state (T-317)
	ribbon.add_group(Ribbon.SYSTEMS_GROUP, Ribbon.TAB_EQUIP, group)
	assert_object(ribbon.added_group(Ribbon.SYSTEMS_GROUP)).is_same(group)
	for preset: StringName in [&"engineering", &"sandbox"]:
		shell.apply_preset(preset)
		await get_tree().process_frame
		assert_bool(group.is_compact()).is_equal(preset == &"sandbox")
		var limit := 1256.0 if preset == &"engineering" else 1280.0
		for tab: StringName in ribbon.tab_ids():
			ribbon.set_active_tab(tab)
			await get_tree().process_frame
			await get_tree().process_frame
			var width := ribbon.get_combined_minimum_size().x
			print("T-198 ribbon tab %s in %s at 1280 px: %.1f px (limit %.1f)" % [tab, preset, width, limit])
			assert_float(width).append_failure_message("the %s tab is %.1f px wide in %s" % [tab, width, preset]).is_less_equal(limit)
		ribbon.set_active_tab(Ribbon.TAB_EQUIP)
		await get_tree().process_frame
		assert_bool(group.is_visible_in_tree()).append_failure_message(preset).is_true()
	# A rebuild of the ribbon keeps the group.
	shell.apply_preset(&"engineering")
	await get_tree().process_frame
	assert_bool(is_instance_valid(group)).is_true()
	assert_object(ribbon.added_group(Ribbon.SYSTEMS_GROUP)).is_same(group)
	host.queue_free()
	await get_tree().process_frame
	get_window().size = window_size

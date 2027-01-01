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


## T-264 contract 1: the group has a Posts button; with no posts rule in the project it is disabled and says how to bring one in, and a
## posts rule enables it.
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


## T-286, T-347: the platform has its furniture in the menu beside it, and each is enabled by its own rule, with the reason in its tooltip.
func test_the_furniture_is_in_the_menu_beside_the_platform() -> void:
	var ribbon: Ribbon = auto_free(Ribbon.new())
	add_child(ribbon)
	var group := _group()
	ribbon.add_group(Ribbon.SYSTEMS_GROUP, group)
	group.set_rules(_rules())
	var platform := group.button(SystemsText.PLATFORM)
	var beside := platform.get_parent().get_node("Arrow") as RibbonMenu
	assert_array(FullRibbon.names(beside)).is_equal([SystemsText.kind_title(SystemsText.PLATFORM_FURNITURE)])
	var chosen: Array = []
	group.kind_chosen.connect(func(kind: String) -> void: chosen.append(kind))
	RibbonMenu.press(platform)
	assert_bool(FullRibbon.choose(beside, SystemsText.kind_title(SystemsText.PLATFORM_FURNITURE))).is_true()
	assert_array(chosen).is_equal(["platform", "platform_furniture"])
	group.set_rules([_rule("platform", SHA_CATENARY, true)])
	assert_bool(platform.disabled).is_false()
	beside.fill()
	assert_bool(beside.get_popup().is_item_disabled(0)).is_true()
	assert_str(beside.get_popup().get_item_tooltip(0)).contains(group.reason(SystemsText.PLATFORM_FURNITURE))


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

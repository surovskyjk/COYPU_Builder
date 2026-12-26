extends GdUnitTestSuite
## The table of what each button does in VR (T-313, contract 2, acceptance 1): every action of [XrActions] is an action of the project's
## action map, bound on the controller it is said to be on for the profiles a user's controllers have, and has a label, a sentence and a
## place on the model of the controller; the labels, Help and the manual say the same.

const _MAP := "res://addons/coypu_xr/openxr_action_map.tres"
## The profiles a controller with a stick and two face buttons comes with: the reference headset's own, and the generic one.
const _PROFILES := ["/interaction_profiles/oculus/touch_controller", "/interaction_profiles/khr/generic_controller"]
const _MANUAL := {"en": "res://../docs/manual/en/30-vr-review.md", "cs": "res://../docs/manual/cs/30-vr-review.md"}
const _TOOLS: Array[StringName] = [&"", &"measure", &"markup"]


func after_test() -> void:
	TranslationServer.set_locale("en")


## `{action name -> {"left": bool, "right": bool}}` of one profile: on which controllers it is bound.
func _bound(profile_path: String) -> Dictionary:
	var out := {}
	var map := load(_MAP) as OpenXRActionMap
	for profile: OpenXRInteractionProfile in map.interaction_profiles:
		if profile.interaction_profile_path != profile_path:
			continue
		for binding: OpenXRIPBinding in profile.bindings:
			var action := String(binding.action.resource_name)
			if not out.has(action):
				out[action] = {}
			for side: String in ["left", "right"]:
				if String(binding.binding_path).begins_with("/user/hand/%s/" % side):
					out[action][side] = String(binding.binding_path)
	return out


## Acceptance 1: each action named exists and is bound on every controller its row can be on, for a right- and a left-handed user.
func test_every_action_is_bound_where_the_table_says() -> void:
	for profile: String in _PROFILES:
		var bound := _bound(profile)
		assert_bool(bound.is_empty()).override_failure_message("%s is not in the action map" % profile).is_false()
		for row in XrActions.TABLE:
			var action := String(XrActions.CONTROLS[row["control"]])
			for pointing in XrInput.SIDES:
				for side in XrInput.SIDES:
					if not XrActions.on_side(row, side, pointing):
						continue
					# The generic profile has no menu button: there the holding hand's upper button is the way to the panel.
					if action == "menu_button" and profile != _PROFILES[0]:
						continue
					assert_bool((bound.get(action, {}) as Dictionary).has(String(side))) \
							.override_failure_message("%s: %s is not bound on the %s controller of %s" % [row["id"], action, side, profile]).is_true()


## The poses, the analog inputs the models show and the vibration are bound on both controllers too.
func test_the_poses_and_the_vibration_are_bound_on_both_controllers() -> void:
	for profile: String in _PROFILES:
		var bound := _bound(profile)
		for action: String in ["aim_pose", "grip_pose", "haptic", "trigger", "grip"]:
			for side: String in ["left", "right"]:
				assert_bool((bound.get(action, {}) as Dictionary).has(side)).override_failure_message("%s: %s %s" % [profile, side, action]).is_true()


## Each face button of the reference controllers is the one the table and the manual name: X and Y on the left, A and B on the right.
func test_the_face_buttons_have_the_letters_the_texts_say() -> void:
	var bound := _bound(_PROFILES[0])
	for control: StringName in [XrActions.LOWER, XrActions.UPPER]:
		for side in XrInput.SIDES:
			var path: String = bound[String(XrActions.CONTROLS[control])][String(side)]
			assert_str(path).contains("/input/%s/" % XrActions.control_name(control, side).to_lower())
	assert_str(bound["menu_button"]["left"]).contains("/input/menu/")


## The drawn controller, on the card and in the hand, is the real one's likeness: the stick on the outer side, the buttons on the inner.
func test_the_controller_is_drawn_as_the_real_one_is() -> void:
	var places := XrHandModel.PLACES
	for button: StringName in [XrActions.LOWER, XrActions.UPPER]:
		assert_float((places[button] as Vector3).x).is_less(-0.004)
		assert_float((places[XrActions.STICK] as Vector3).x).is_greater(0.004)
	assert_float((places[XrActions.UPPER] as Vector3).z).is_less((places[XrActions.LOWER] as Vector3).z)
	assert_float((places[XrActions.MENU] as Vector3).z).is_greater((places[XrActions.STICK] as Vector3).z)


func test_every_action_has_its_texts_and_a_place_on_the_controller() -> void:
	for row in XrActions.TABLE:
		assert_str(XrActions.label(row["id"])).override_failure_message(String(row["id"])).is_not_empty()
		assert_str(XrActions.sentence(row["id"])).override_failure_message(String(row["id"])).is_not_empty()
		assert_bool(XrHandModel.PLACES.has(row["control"])).is_true()
		assert_int(XrHandModel.PARTS.find(row["control"])).is_greater(0)
		assert_bool((row["modes"] as Array).is_empty()).is_false()


## The rows of a mode: the pointing hand has the ray and the stick, the holding hand the panel, and they swap for a left-handed user; the
## menu button stays on the left controller.
func test_the_rows_follow_the_mode_the_tool_and_the_hand() -> void:
	var ids := func(mode: XrRig.Mode, side: StringName, pointing: StringName, tool: StringName) -> Array:
		return XrActions.rows(mode, side, pointing, tool).map(func(row: Dictionary) -> StringName: return row["id"])
	assert_array(ids.call(XrRig.Mode.WALK, XrInput.RIGHT, XrInput.RIGHT, &"")).contains_exactly([&"press", &"move", &"turn"])
	assert_array(ids.call(XrRig.Mode.WALK, XrInput.LEFT, XrInput.RIGHT, &"")).contains_exactly([&"panel", &"recentre", &"panel_menu", &"help"])
	assert_array(ids.call(XrRig.Mode.CAB, XrInput.RIGHT, XrInput.RIGHT, &"")).contains_exactly([&"press", &"turn", &"play"])
	assert_array(ids.call(XrRig.Mode.TABLE, XrInput.LEFT, XrInput.RIGHT, &"")).contains([&"grab"])
	assert_array(ids.call(XrRig.Mode.WALK, XrInput.RIGHT, XrInput.RIGHT, &"measure")).contains_exactly([&"measure_point", &"move", &"turn"])
	assert_array(ids.call(XrRig.Mode.WALK, XrInput.LEFT, XrInput.LEFT, &"")).contains_exactly([&"press", &"move", &"turn", &"panel_menu"])
	assert_array(ids.call(XrRig.Mode.WALK, XrInput.RIGHT, XrInput.LEFT, &"")).contains_exactly([&"panel", &"recentre", &"help"])


## The manual's table of buttons says each action in the same words as Help, in both languages.
func test_the_manual_has_every_action_in_the_same_words() -> void:
	for locale: String in _MANUAL:
		TranslationServer.set_locale(locale)
		var text := FileAccess.get_file_as_string(ProjectSettings.globalize_path("res://").path_join(String(_MANUAL[locale]).trim_prefix("res://")))
		assert_str(text).is_not_empty()
		for row in XrActions.TABLE:
			assert_str(text).override_failure_message("%s: the manual lacks '%s'" % [locale, XrActions.sentence(row["id"])]) \
					.contains(XrActions.sentence(row["id"]))
			assert_str(text).contains(XrActions.control_name(row["control"], XrInput.LEFT if row["hand"] != XrActions.POINTING else XrInput.RIGHT))

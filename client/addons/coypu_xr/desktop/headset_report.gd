class_name XrHeadsetReport
extends RefCounted
## *Copy the report* (T-324, contract 5): the facts, the test's answer and the steps as plain text, for someone who helps from afar. It leaves
## out the user's name, the computer's name, the folders under the user's profile, and anything that looks like a serial number.

const REMOVED := "…"
## Long words of digits and capital letters with at least four digits: how makers write serial numbers. OpenXR's error names have an underscore.
const SERIAL := "\\b(?=(?:[A-Z]*[0-9]){4})[0-9A-Z]{10,}\\b"


static func text_of(facts: Dictionary, choice: Dictionary, test: Dictionary, live: Dictionary, steps: Array[Dictionary]) -> String:
	var lines := PackedStringArray([TranslationServer.translate("COYPU Builder: connecting a VR headset"), "",
		"Builder %s · Godot %s · %s" % [ProjectSettings.get_setting("application/config/version", ""), Engine.get_version_info()["string"], facts["platform"]],
		TranslationServer.translate("Chosen: %s, %s") % [XrHeadsetNames.headset(choice["headset"]).get("name", TranslationServer.translate("another headset")),
			TranslationServer.translate("cable") if choice["way"] == XrHeadsetAdvice.CABLE else TranslationServer.translate("wireless")]])
	for step in steps:
		lines.append_array(["", "%s [%s]" % [step["title"], XrHeadsetAdvice.state_text(step["state"])]])
		for line: Dictionary in step["lines"]:
			if line["key"] != "connection.how":
				lines.append("- " + String(line["text"]))
	lines.append_array(["", TranslationServer.translate("Facts:")])
	for source: Array in [["pc", facts], ["test", test], ["session", live]]:
		for key: String in source[1]:
			lines.append("%s.%s = %s" % [source[0], key, JSON.stringify(source[1][key])])
	return clean("\n".join(lines) + "\n", OS.get_environment("USERPROFILE") if OS.get_name() == "Windows" else OS.get_environment("HOME"),
			[OS.get_environment("USERNAME"), OS.get_environment("USER"), OS.get_environment("COMPUTERNAME")])


## `text` without the folder `profile`, the names `private`, and serial numbers.
static func clean(text: String, profile: String, private: Array) -> String:
	var out := text
	if not profile.is_empty():
		var forward := profile.replace("\\", "/")
		for form: String in [profile.replace("\\", "\\\\"), profile, forward]:
			out = out.replacen(form, "<%s>" % TranslationServer.translate("your folder"))
	for word: String in private:
		if word.length() >= 2:
			out = _replace(out, "(?i)(?<![\\p{L}\\p{N}_])%s(?![\\p{L}\\p{N}_])" % _escaped(word))
	return _replace(out, SERIAL)


static func _replace(text: String, pattern: String) -> String:
	var expression := RegEx.new()
	return expression.sub(text, REMOVED, true) if expression.compile(pattern) == OK else text


static func _escaped(word: String) -> String:
	var out := ""
	for letter in word:
		out += letter if letter.is_valid_identifier() or letter.is_valid_int() else "\\" + letter
	return out

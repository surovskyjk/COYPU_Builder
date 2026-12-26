class_name TourLessons
extends RefCounted
## The lessons of the tutorial (T-323): one JSON file each in `lessons/`, read when the tutorial is first asked for, never as the app
## starts. A text is a key of the catalogue. A control is named in square brackets, `[Build corridor]`, by the control's own key, so the
## text shows the name the control has in the interface's language, and a renamed control is found by the tests.
##
## A lesson: `id`, `title`, `summary`, `minutes`, `works_in` (`sample` or `practice`), `steps`, and `end`, the text after the last step.
## A step: `id`, `title`, `text`, `targets` (names of [TourRegistry], the first one shown wins), and optionally `until` (the condition that
## ends it; without one the user presses Next), `requires` (a condition without which the step cannot be done), `show_me` (an action),
## `begin` (an action run as the step begins, only to make room on the screen), `restarts`: true for a step that starts the app again,
## `opens`: true for the step that opens the project the lesson works in, and `pictured`: true for the step in the manual's picture.

const FOLDER := "res://addons/coypu_tour/lessons/"
const ORDER: Array[String] = [
	"look_around", "own_line", "section_and_volumes", "along_the_line", "trains_and_timetables", "drawings_and_exports", "virtual_reality",
]

static var _lessons: Array[Dictionary] = []
static var _control_name: RegEx


## Every lesson, in the order they are learnt.
static func all() -> Array[Dictionary]:
	if _lessons.is_empty():
		for id in ORDER:
			var read: Variant = JSON.parse_string(FileAccess.get_file_as_string(FOLDER + id + ".json")) if FileAccess.file_exists(FOLDER + id + ".json") else null
			if read is Dictionary:
				_lessons.append(read)
	return _lessons


static func lesson(id: String) -> Dictionary:
	for each in all():
		if each["id"] == id:
			return each
	return {}


static func steps(id: String) -> Array:
	return lesson(id).get("steps", [])


## The place of the lesson in the tutorial, counted from 1.
static func number(id: String) -> int:
	for index in all().size():
		if all()[index]["id"] == id:
			return index + 1
	return 0


## The lesson after `id`, or "".
static func after(id: String) -> String:
	var next := number(id)
	return String(all()[next]["id"]) if next > 0 and next < all().size() else ""


## The first lesson not in `finished`, or "" when all are.
static func first_open(finished: PackedStringArray) -> String:
	for each in all():
		if not finished.has(String(each["id"])):
			return each["id"]
	return ""


## `key` in the interface's language, with every control's name in it as the control shows it, in quotation marks.
static func shown(key: String) -> String:
	return named(String(TranslationServer.translate(key)))


## `text`, which is in the interface's language already, with every control's name as the control shows it.
static func named(text: String) -> String:
	var out := text
	for found in names_in(text):
		out = out.replace("[%s]" % found, TranslationServer.translate("“%s”") % control_text(found))
	return out


## The controls named in a text.
static func names_in(text: String) -> PackedStringArray:
	if _control_name == null:
		_control_name = RegEx.create_from_string("\\[([^\\]]+)\\]")
	var out := PackedStringArray()
	for each in _control_name.search_all(text):
		out.append(each.get_string(1))
	return out


## The text of the control `key`: a key of the catalogue, with `|` and the context after it where the key has one.
static func control_text(key: String) -> String:
	var context := key.get_slice("|", 1) if key.contains("|") else ""
	return String(TranslationServer.translate(key.get_slice("|", 0), context)).trim_suffix("…").trim_suffix(" ▾")

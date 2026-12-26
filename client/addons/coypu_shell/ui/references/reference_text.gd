class_name ReferenceText
extends RefCounted
## The words of the external references (T-312, ADR 0032): what each storage and state is called, where a source's files lie, what
## someone else sees who opens the project, and what to do about a file that changed or is not found. Every place that speaks of a
## reference takes its words from here, so the panel, the Layers row, the Inspector and the import dialog say the same thing.

const EMBEDDED := "embedded"
const LINKED := "linked"
const ONLINE := "online"
const OK := "ok"
const CHANGED := "changed"
const MISSING := "missing"
const UNMAPPED := "root_unmapped"
const UNCHECKED := "unchecked"
const PROJECT_ROOT := "project"
const STATUSES: Array[String] = ["", "wip", "shared", "published", "archived"]
## The states that ask the user for something, and those whose files are not found.
const TROUBLED: Array[String] = [CHANGED, MISSING, UNMAPPED]
const LOST: Array[String] = [MISSING, UNMAPPED]


## A size in the words of a file manager: "640 MB", "1.2 GB".
static func size(bytes: int) -> String:
	if bytes >= 1000000000:
		return TranslationServer.translate("%s GB") % Fmt.number(float(bytes) / 1.0e9, 1)
	if bytes >= 1000000:
		return TranslationServer.translate("%s MB") % Fmt.number(float(bytes) / 1.0e6, 1 if bytes < 100000000 else 0)
	if bytes > 0:
		return TranslationServer.translate("%s kB") % Fmt.count(maxi(1, roundi(float(bytes) / 1000.0)))
	return TranslationServer.translate("%s kB") % Fmt.count(0)


static func kind(kind_id: String) -> String:
	var titles := UiShell.kind_titles()
	titles["basemap"] = TranslationServer.translate("Drawing")
	return String(titles.get(kind_id, kind_id.capitalize()))


static func storage(storage_id: String) -> String:
	match storage_id:
		EMBEDDED:
			return TranslationServer.translate("In the project", "reference storage")
		LINKED:
			return TranslationServer.translate("Linked")
		ONLINE:
			return TranslationServer.translate("Online")
	return storage_id


## The word of a reference's state. A link only another computer knows the place of is told apart from a named folder not set here.
static func state(reference: Dictionary) -> String:
	if String(reference.get("storage", "")) != LINKED:
		return TranslationServer.translate("Nothing to do", "reference state")
	match String(reference.get("state", "")):
		OK:
			return TranslationServer.translate("Up to date")
		CHANGED:
			return TranslationServer.translate("Changed on disk")
		MISSING:
			return TranslationServer.translate("File missing")
		UNMAPPED:
			return TranslationServer.translate("Place not known") if unmapped_root(reference).is_empty() else TranslationServer.translate("Folder not set")
		UNCHECKED:
			return TranslationServer.translate("Not checked yet")
	return String(reference.get("state", ""))


## The theme's text variation (see [ThemeText]) that colours the state's word.
static func state_colour(reference: Dictionary) -> StringName:
	if String(reference.get("storage", "")) != LINKED:
		return ThemeText.MUTED
	match String(reference.get("state", "")):
		OK:
			return ThemeText.SUCCESS
		CHANGED:
			return ThemeText.WARNING
		MISSING, UNMAPPED:
			return ThemeText.ERROR
	return ThemeText.MUTED


static func status(status_id: String) -> String:
	match status_id:
		"wip":
			return TranslationServer.translate("Work in progress")
		"shared":
			return TranslationServer.translate("Shared", "reference status")
		"published":
			return TranslationServer.translate("Published")
		"archived":
			return TranslationServer.translate("Archived")
	return TranslationServer.translate("Not given", "reference status")


## The named folder this computer has no place for, or "" when none is the reason.
static func unmapped_root(reference: Dictionary) -> String:
	for file: Dictionary in reference.get("files", []):
		if String(file.get("state", "")) == UNMAPPED and not String(file.get("root", "")) in ["", PROJECT_ROOT]:
			return String(file["root"])
	return ""


## Where the source's files are, and who else sees them.
static func place(reference: Dictionary) -> String:
	var files: Array = reference.get("files", [])
	match String(reference.get("storage", "")):
		ONLINE:
			return TranslationServer.translate("It comes from an online service. The project keeps the request, and another computer fetches the data again.")
		EMBEDDED:
			if files.is_empty():
				return TranslationServer.translate("It is inside the project file, so others see it too.")
			return TranslationServer.translate_plural(
				"Its file is inside the project file. Others see it too, and the original can be moved or deleted.",
				"Its files are inside the project file. Others see them too, and the originals can be moved or deleted.", files.size())
	if files.is_empty():
		return ""
	var first: Dictionary = files[0]
	var root := String(first.get("root", ""))
	var path := String(first.get("path", ""))
	if root.is_empty():
		return TranslationServer.translate("Only this computer knows where the file is. Others do not see it until they show its place with Locate, or until you send it to them with Pack project.")
	if root != PROJECT_ROOT:
		return TranslationServer.translate("It is in the named folder “%s”: %s. Others see it once they set that folder on their computer, in Settings.") % [root, path]
	if path.begins_with("../"):
		return TranslationServer.translate("It is outside the project's folder: %s. Others have to show its place once, with Locate.") % path
	return TranslationServer.translate("It is in the project's folder: %s. Others see it when they get the whole folder, not the project file alone.") % path


## Why one file is not as the project read it, in this app's words; `fallback` is the backend's English, for a reason without words here.
static func reason(key: String, fallback: String) -> String:
	match key:
		"reference.file_missing":
			return TranslationServer.translate("It was not found.")
		"reference.place_unknown":
			return TranslationServer.translate("This computer does not know where it is.")
		"reference.root_unmapped":
			return TranslationServer.translate("Its named folder has no place on this computer.")
		"reference.link_outside":
			return TranslationServer.translate("The link leads outside the project's folder. Show the file once with Locate to allow it on this computer.")
		"reference.link_redirected":
			return TranslationServer.translate("The link leads through another link on the disk, which is not followed. Show the file itself with Locate.")
		"reference.no_answer":
			return TranslationServer.translate("Its drive did not answer in time.")
		"reference.root_unreachable":
			return TranslationServer.translate("Its folder or its drive cannot be reached now.")
		"reference.unreadable":
			return TranslationServer.translate("It is there, but it cannot be read. Another program may be using it.")
	return fallback


## What the state means and what to do about it, or "" when there is nothing to do. `shown` says whether the project still shows what was
## read before.
static func advice(reference: Dictionary, shown: bool) -> String:
	if String(reference.get("storage", "")) != LINKED:
		return ""
	var kept := (
		TranslationServer.translate("The project still shows what it read before.")
		if shown
		else TranslationServer.translate("It cannot be shown until the file is found.")
	)
	for file: Dictionary in reference.get("files", []):
		var key: Variant = file.get("reason_key")
		if key in ["reference.link_outside", "reference.link_redirected"]:
			return "%s %s" % [reason(String(key), ""), kept]
		if key in ["reference.root_unreachable", "reference.unreadable"]:
			return "%s %s" % [reason(String(key), ""), TranslationServer.translate("Check now looks again.")]
	match String(reference.get("state", "")):
		CHANGED:
			if not shown:
				return TranslationServer.translate("The file changed after the project read it, and the earlier content is not kept here, so nothing is shown. Reload takes the new content.")
			return TranslationServer.translate("The file changed after the project read it. The project still shows the earlier content. Reload takes the new content and lists what changed; Undo takes it back.")
		MISSING:
			return "%s %s" % [TranslationServer.translate("The file is not where it was. Locate… finds it again by its content, even under another name."), kept]
		UNMAPPED:
			var root := unmapped_root(reference)
			if root.is_empty():
				return "%s %s" % [TranslationServer.translate("The file was linked on another computer, and this one does not know where it is. Use Locate."), kept]
			return "%s %s" % [TranslationServer.translate("This computer has no folder for “%s” yet. Set it in Named folders, or use Locate.") % root, kept]
		UNCHECKED:
			return TranslationServer.translate("The file was not looked at yet, or its drive did not answer in time. Check now looks again.")
	return ""


## The line of the panel about the project file's size: how large it is, and how much of it is data read from other files.
static func summary(project_bytes: int, embedded_bytes: int, linked_bytes: int) -> String:
	var parts := PackedStringArray()
	if project_bytes <= 0:
		parts.append(TranslationServer.translate("The project has not been saved yet."))
	else:
		parts.append(TranslationServer.translate("The project file has %s.") % _in_line(project_bytes))
	if embedded_bytes > 0:
		parts.append(TranslationServer.translate("Embedded data: %s.") % _in_line(embedded_bytes))
	if linked_bytes > 0:
		parts.append(TranslationServer.translate("Linked files outside it: %s.") % _in_line(linked_bytes))
	return " ".join(parts)


## A size for a sentence: the line does not break between the number and its unit.
static func _in_line(bytes: int) -> String:
	return size(bytes).replace(" ", "\u00a0")


## The status bar's notice, or "" when no reference asks for anything.
static func notice(changed: int, lost: int) -> String:
	if changed > 0 and lost > 0:
		return TranslationServer.translate_plural("%s reference needs attention", "%s references need attention", changed + lost) % Fmt.count(changed + lost)
	if changed > 0:
		return TranslationServer.translate_plural("%s reference changed", "%s references changed", changed) % Fmt.count(changed)
	if lost > 0:
		return TranslationServer.translate_plural("%s reference not found", "%s references not found", lost) % Fmt.count(lost)
	return ""


## "3 added, 1 changed, 0 removed" after a reload, for the status bar.
static func reloaded(source_name: String, result: Dictionary) -> String:
	return TranslationServer.translate("“%s” was reloaded: %s added, %s changed, %s removed.") % [
		source_name, Fmt.count(int(result.get("added", 0)), true), Fmt.count(int(result.get("changed", 0)), true), Fmt.count(int(result.get("removed", 0)), true),
	]


## One line for the Inspector and the Data sources popover: "Linked · 640 MB · Changed on disk".
static func line(reference: Dictionary) -> String:
	var parts := PackedStringArray([storage(String(reference.get("storage", "")))])
	if int(reference.get("bytes", 0)) > 0:
		parts.append(size(int(reference["bytes"])))
	if String(reference.get("storage", "")) == LINKED:
		parts.append(state(reference))
	return " · ".join(parts)

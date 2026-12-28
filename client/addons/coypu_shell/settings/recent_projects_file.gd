class_name RecentProjectsFile
extends RefCounted
## The list of recent projects that other programs may read (T-343): the app's Recent menu, in a file whose place and format are agreed in
## `docs/data-contracts/launcher.md`. [UserSettings] keeps the menu itself; this is written after it, and read here only for what the menu
## does not know of a project: when it was used last, and its id.

const FILE_NAME := "recent-projects.json"
const FORMAT := "coypu-recent-projects"
const VERSION := 1


## The folder of the file, or "" if the environment does not say where the user's profile is.
static func folder() -> String:
	var override := IpcDiscovery.coypu_home()
	if not override.is_empty():
		return override
	if OS.get_name() == "Windows":
		var local := OS.get_environment("LOCALAPPDATA")
		return "" if local.is_empty() else local.path_join("COYPU Builder")
	var data := OS.get_environment("XDG_DATA_HOME")
	if data.is_absolute_path():
		return data.path_join("coypu-builder")
	var home := OS.get_environment("HOME")
	return "" if home.is_empty() else home.path_join(".local/share/coypu-builder")


## Writes `paths`, newest first, into `into`. `used` is the path just opened or saved, with the id of its project; it gets the present time.
## The other entries keep the time and id they had. Without `used` a file that lists the same projects stays as it is. Returns false when
## the file could not be written.
static func write(into: String, paths: PackedStringArray, used: String = "", project_id: String = "") -> bool:
	if into.is_empty():
		return false
	var target := into.path_join(FILE_NAME)
	var before := read(target)
	if used.is_empty() and PackedStringArray(before.map(func(entry: Dictionary) -> String: return entry["path"])) == paths:
		return true
	var known := {}
	for entry in before:
		known[entry["path"]] = entry
	var projects: Array[Dictionary] = []
	for path in paths:
		var entry: Dictionary = known.get(path, {"path": path, "used_at": null, "project_id": null})
		if path == used:
			entry["used_at"] = Time.get_datetime_string_from_system(true) + "Z"
			entry["project_id"] = null if project_id.is_empty() else project_id
		projects.append(entry)
	return _replace(target, JSON.stringify({"format": FORMAT, "version": VERSION, "projects": projects}, "  ", false) + "\n")


## The entries of the file at `target`: `path`, `used_at` and `project_id`, the last two null when not known. Empty for no file and for one
## that is damaged or of another format.
static func read(target: String) -> Array[Dictionary]:
	var entries: Array[Dictionary] = []
	if not FileAccess.file_exists(target):
		return entries
	var json := JSON.new()
	if json.parse(FileAccess.get_file_as_string(target)) != OK or not json.data is Dictionary:
		return entries
	var data: Dictionary = json.data
	if str(data.get("format")) != FORMAT or str(data.get("version")).to_float() != VERSION or not data.get("projects") is Array:
		return entries
	for entry: Variant in data["projects"]:
		if entry is Dictionary and entry.get("path") is String:
			var used_at: Variant = entry.get("used_at")
			var project_id: Variant = entry.get("project_id")
			entries.append({"path": entry["path"], "used_at": used_at if used_at is String else null,
				"project_id": project_id if project_id is String else null})
	return entries


## Writes beside `target` and renames, so a reader never sees half a list.
static func _replace(target: String, text: String) -> bool:
	var beside := "%s.tmp-%d" % [target, OS.get_process_id()]
	DirAccess.make_dir_recursive_absolute(target.get_base_dir())
	var file := FileAccess.open(beside, FileAccess.WRITE)
	var written := file != null and file.store_string(text)
	if file != null:
		file.close()
	if written and DirAccess.rename_absolute(beside, target) == OK:
		return true
	DirAccess.remove_absolute(beside)
	push_warning("RecentProjectsFile: could not write %s" % FILE_NAME)
	return false

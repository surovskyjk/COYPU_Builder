class_name ReferencePlaces
extends RefCounted
## Where a file lies, seen from the project (T-312, ADR 0032 point 4): in the project's folder, in a named folder of this computer, or
## elsewhere. Pure functions on paths; nothing here opens a file. The backend decides the link that is stored, and this only tells the
## user beforehand.

const ELSEWHERE := ""


## `{root, path}` of the absolute `path`: root "project" with the path from the folder of `project_path`, a name of `folders` (name ->
## absolute folder) with the path from its folder, or "" with an empty path.
static func seen_from(path: String, project_path: String, folders: Dictionary) -> Dictionary:
	if not project_path.is_empty():
		var inside := relative(path, project_path.replace("\\", "/").get_base_dir())
		if not inside.is_empty():
			return {"root": ReferenceText.PROJECT_ROOT, "path": inside}
	var best := {"root": ELSEWHERE, "path": ""}
	var longest := -1
	for root: String in folders:
		var folder := String(folders[root])
		var inside := relative(path, folder)
		if not inside.is_empty() and folder.length() > longest:
			best = {"root": root, "path": inside}
			longest = folder.length()
	return best


## `path` seen from `folder`, or "" when it is not inside it. Windows does not tell upper from lower case.
static func relative(path: String, folder: String) -> String:
	if folder.is_empty():
		return ""
	var wanted := path.replace("\\", "/").simplify_path()
	var base := folder.replace("\\", "/").simplify_path().trim_suffix("/") + "/"
	var same := wanted.to_lower().begins_with(base.to_lower()) if OS.get_name() == "Windows" else wanted.begins_with(base)
	return wanted.substr(base.length()) if same else ""


## The folder "<project>_files" beside the project, which holds the copies, or "" while the project has no file.
static func copies_folder(project_path: String) -> String:
	if project_path.is_empty():
		return ""
	var tidy := project_path.replace("\\", "/")
	return tidy.get_base_dir().path_join(tidy.get_file().get_basename() + "_files")


## The absolute path of a linked file on this computer, or "" when it is not known. `folders` are this computer's named folders.
static func on_disk(file: Dictionary, project_path: String, folders: Dictionary) -> String:
	var root := String(file.get("root", ""))
	var path := String(file.get("path", ""))
	if root.is_empty() or path.is_empty():
		return ""
	var base := project_path.replace("\\", "/").get_base_dir() if root == ReferenceText.PROJECT_ROOT else String(folders.get(root, ""))
	return base.path_join(path).simplify_path() if not base.is_empty() else ""


## Whether `text` may name a folder: 1 to 40 lower-case letters, digits, "-" and "_", beginning with a letter, and not "project".
static func is_root_name(text: String) -> bool:
	var pattern := RegEx.create_from_string("^[a-z][a-z0-9_-]{0,39}$")
	return text != ReferenceText.PROJECT_ROOT and pattern.search(text) != null

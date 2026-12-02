class_name UserSettings
extends RefCounted
## Per-user client preferences (T-140): the interface style and the floating-panel opacity. Stored in a
## [ConfigFile] at [code]user://settings.cfg[/code]; never project data, never part of a saved project.
##
## A missing, unreadable or hand-damaged file gives the defaults and never an error dialog: every value is
## validated on load and anything that is not what it should be is ignored. An instance built with an empty
## path is memory-only ([method save] is a no-op), which is what the capture driver and the tests use so
## that they never touch the real file.
##
## Opacity is clamped to [constant UiPreset.OPACITY_MIN] .. [constant UiPreset.OPACITY_MAX]. Until the user
## picks one, [method panel_opacity] answers with the current preset's own default.
##
## The recent project files (T-145 B) are in their own `[recent]` section: absolute paths, most recent first, at most
## [constant RECENT_MAX], no duplicates. They are the user's own paths and never part of a project.

const DEFAULT_PATH := "user://settings.cfg"
const SECTION := "interface"
const RECENT_SECTION := "recent"
const RECENT_MAX := 8
const _RECENT_KEY_PREFIX := "file_"

signal changed()

## The one memory-only instance of a process, kept across scene reloads (see [method shared_memory]).
static var _shared_memory: UserSettings

var _path := ""
var _preset_id: StringName = UiPreset.DEFAULT_ID
var _opacity := -1.0  # < 0: not chosen
var _source_boundaries := false  # View > Source boundaries (T-135 Part B)
var _recent := PackedStringArray()


## `path` is the file to read now and to write on [method save]; empty means memory-only.
func _init(path: String = "") -> void:
	_path = path
	if not path.is_empty():
		_load()


## The settings of the current user, read from [constant DEFAULT_PATH].
static func for_user() -> UserSettings:
	return UserSettings.new(DEFAULT_PATH)


## The memory-only settings of a capture run (T-145 B): one instance for the whole process, so a scene reload keeps the
## choices made in it and never reads or writes the user's file.
static func shared_memory() -> UserSettings:
	if _shared_memory == null:
		_shared_memory = UserSettings.new()
	return _shared_memory


func path() -> String:
	return _path


func preset_id() -> StringName:
	return _preset_id


## An unknown id is ignored (the previous value stays).
func set_preset_id(id: StringName) -> void:
	if not UiPreset.is_known(id) or id == _preset_id:
		return
	_preset_id = id
	changed.emit()


## The chosen opacity, or the current preset's default when none was chosen.
func panel_opacity() -> float:
	if _opacity < 0.0:
		return UiPreset.builtin(_preset_id).panel_opacity
	return _opacity


func has_panel_opacity() -> bool:
	return _opacity >= 0.0


func set_panel_opacity(x: float) -> void:
	var clamped := UiPreset.clamp_opacity(x)
	if clamped == _opacity:
		return
	_opacity = clamped
	changed.emit()


## Whether the terrain's source boundaries are drawn (View > Source boundaries, T-135 Part B). Off until chosen.
func terrain_source_boundaries() -> bool:
	return _source_boundaries


func set_terrain_source_boundaries(on: bool) -> void:
	if on == _source_boundaries:
		return
	_source_boundaries = on
	changed.emit()


## The recent project files, most recent first (at most [constant RECENT_MAX]).
func recent_files() -> PackedStringArray:
	return PackedStringArray(_recent)


## Moves `path` to the top of the recent list. A relative or empty path is ignored; a path already in the list is moved,
## not repeated; the list is cut to [constant RECENT_MAX].
func push_recent(path: String) -> void:
	if path.is_empty() or not path.is_absolute_path():
		return
	var next := PackedStringArray([path])
	for entry in _recent:
		if entry != path and next.size() < RECENT_MAX:
			next.append(entry)
	if next == _recent:
		return
	_recent = next
	changed.emit()


func remove_recent(path: String) -> void:
	if not _recent.has(path):
		return
	var next := PackedStringArray()
	for entry in _recent:
		if entry != path:
			next.append(entry)
	_recent = next
	changed.emit()


## Writes the file. False when memory-only or when the write fails (the caller may carry on: a preference
## that cannot be stored is not worth interrupting the user for).
func save() -> bool:
	if _path.is_empty():
		return false
	var config := ConfigFile.new()
	config.set_value(SECTION, "preset", String(_preset_id))
	if _opacity >= 0.0:
		config.set_value(SECTION, "panel_opacity", _opacity)
	config.set_value(SECTION, "terrain_source_boundaries", _source_boundaries)
	for index in _recent.size():
		config.set_value(RECENT_SECTION, "%s%d" % [_RECENT_KEY_PREFIX, index], _recent[index])
	var err := config.save(_path)
	if err != OK:
		push_warning("UserSettings: could not write %s (%s)" % [_path, error_string(err)])
	return err == OK


## Reads the file by hand instead of through [ConfigFile.load]: a damaged file makes ConfigFile print an engine
## error, and the contract here is that it never does anything visible. The file ConfigFile writes is plain
## `key = value` lines under `[interface]`; lines that are not that are skipped.
func _load() -> void:
	if not FileAccess.file_exists(_path):
		return
	var section := ""
	for raw_line in FileAccess.get_file_as_string(_path).split("\n"):
		var line := raw_line.strip_edges()
		if line.begins_with("["):
			section = line.trim_prefix("[").trim_suffix("]").strip_edges()
			continue
		if line.is_empty() or line.begins_with(";"):
			continue
		var equals := line.find("=")
		if equals < 1:
			continue
		var key := line.substr(0, equals).strip_edges()
		var value := line.substr(equals + 1).strip_edges()
		if section == RECENT_SECTION:
			_load_recent(key, value)
			continue
		if section != SECTION:
			continue
		if key == "preset" and value.length() >= 2 and value.begins_with("\"") and value.ends_with("\""):
			var candidate := StringName(value.substr(1, value.length() - 2))
			if UiPreset.is_known(candidate):
				_preset_id = candidate
		elif key == "panel_opacity" and value.is_valid_float():
			var number := value.to_float()
			if is_finite(number):
				_opacity = UiPreset.clamp_opacity(number)
		elif key == "terrain_source_boundaries" and (value == "true" or value == "false"):
			_source_boundaries = value == "true"


## One `file_<n>` line of the `[recent]` section: a quoted absolute path, kept once and up to [constant RECENT_MAX]. Anything
## else in the section is skipped.
func _load_recent(key: String, value: String) -> void:
	if not key.begins_with(_RECENT_KEY_PREFIX) or value.length() < 2 or not value.begins_with("\"") or not value.ends_with("\""):
		return
	var path: Variant = str_to_var(value)
	if not (path is String) or not (path as String).is_absolute_path() or _recent.has(path) or _recent.size() >= RECENT_MAX:
		return
	_recent.append(path)

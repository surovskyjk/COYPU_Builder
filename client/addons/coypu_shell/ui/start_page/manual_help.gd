class_name ManualHelp
extends Node
## Opens the user manual that comes with the application (T-306): its index in the interface's language, in whatever program the system
## opens such a file with. F1 does it from the main window and from every dialog and menu. The status line always says where the
## file is, so the manual is found even when no program opens it.

## Where the manual may lie: beside the client in a checkout, or beside the program.
const FOLDERS: Array[String] = ["../docs/manual", "docs/manual"]
const INDEX := "index.md"
const FALLBACK_LANGUAGE := "en"

## Test seams: `func(path: String) -> Error` opens the file, and `func() -> PackedStringArray` gives the folders looked in.
var open_file := Callable()
var folders := Callable()

var _opened_frame := -1


func _ready() -> void:
	for window: Node in get_tree().root.find_children("*", "Window", true, false):
		_watch(window)
	get_tree().node_added.connect(_watch)


func _input(event: InputEvent) -> void:
	if _on_key(event):
		get_viewport().set_input_as_handled()


func _watch(node: Node) -> void:
	var window := node as Window
	if window != null and not window.window_input.is_connected(_on_key):
		window.window_input.connect(_on_key)


## F1 without a modifier opens the manual, once for the key press even when two windows report it.
func _on_key(event: InputEvent) -> bool:
	var key := event as InputEventKey
	if key == null or not key.pressed or key.echo or key.keycode != KEY_F1 or key.get_modifiers_mask() != 0:
		return false
	if _opened_frame != Engine.get_process_frames():
		_opened_frame = Engine.get_process_frames()
		open()
	return true


## Opens the index and says where it is. False when there is no manual, or no program opened it.
func open() -> bool:
	var path := index_path()
	if path.is_empty():
		EventBus.status_message.emit(tr("The manual was not found beside the application"))
		return false
	var error: Error = open_file.call(path) if open_file.is_valid() else OS.shell_open(path)
	if error != OK:
		EventBus.status_message.emit(tr("No program opened the manual. It is here: %s") % path)
		return false
	EventBus.status_message.emit(tr("The manual: %s") % path)
	return true


## The index in the interface's language, else in English; "" where no manual is.
func index_path() -> String:
	var found: PackedStringArray = folders.call() if folders.is_valid() else default_folders()
	return index_in(found, language_of(TranslationServer.get_locale(), TranslationServer.get_loaded_locales()))


static func default_folders() -> PackedStringArray:
	var bases := PackedStringArray([ProjectSettings.globalize_path("res://"), OS.get_executable_path().get_base_dir()])
	var out := PackedStringArray()
	for base in bases:
		if not base.is_empty():
			for folder in FOLDERS:
				out.append(base.path_join(folder).simplify_path())
	return out


## The language the interface shows: the locale's own when a translation into it is loaded, else English.
static func language_of(locale: String, loaded: PackedStringArray) -> String:
	var language := locale.get_slice("_", 0)
	for each in loaded:
		if each.get_slice("_", 0) == language:
			return language
	return FALLBACK_LANGUAGE


static func index_in(found: PackedStringArray, language: String) -> String:
	for each: String in [language, FALLBACK_LANGUAGE]:
		for folder in found:
			var path := folder.path_join(each).path_join(INDEX)
			if FileAccess.file_exists(path):
				return path
	return ""

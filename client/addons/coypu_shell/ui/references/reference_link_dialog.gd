class_name ReferenceLinkDialog
extends ConfirmationDialog
## "Link…" (T-312, ADR 0032 point 4): writes an embedded source's files to a folder and links them there. The folder is the one beside the
## project unless the user chooses another, and the dialog says what others will see of a link there. The folder beside the project needs
## a saved project, so for one that was never saved the dialog offers to save it.

## `folder` is "" for the folder beside the project, else an absolute folder.
signal link_confirmed(source_id: String, folder: String)
signal save_requested()

const WIDTH_PX := 600

var _store: ReferenceStore
var _entry := {}
var _intro: Label
var _beside: CheckBox
var _elsewhere: CheckBox
var _path: LineEdit
var _browse: Button
var _who: Label
var _save: Button
var _folder_dialog: FileDialog


func _init() -> void:
	name = "ReferenceLinkDialog"
	visible = false
	exclusive = true
	dialog_close_on_escape = true
	ok_button_text = tr("Write and link")
	cancel_button_text = tr("Cancel")
	min_size = Vector2i(WIDTH_PX, 0)
	_build()
	confirmed.connect(func() -> void: link_confirmed.emit(String(_entry.get("source_id", "")), folder()))
	EventBus.project_state_changed.connect(_refresh)


## Opens the dialog for the embedded reference `entry`.
func ask(entry: Dictionary, store: ReferenceStore) -> void:
	_entry = entry
	_store = store
	title = tr("Link “%s”") % String(entry.get("name", ""))
	var files: Array = entry.get("files", [])
	_intro.text = tr_n(
		"Its file (%s) is written to a folder, and the project keeps a link to it. The project file gets smaller, and the file can be opened and updated by others.",
		"Its files (%s) are written to a folder, and the project keeps links to them. The project file gets smaller, and the files can be opened and updated by others.",
		files.size()) % ReferenceText.size(int(entry.get("bytes", 0)))
	_beside.button_pressed = true
	_path.text = ""
	_refresh()
	popup_centered(Vector2i(WIDTH_PX, 0))
	get_ok_button().grab_focus()


## The chosen folder, or "" for the one beside the project.
func folder() -> String:
	return "" if _beside.button_pressed else _path.text.strip_edges()


func beside_choice() -> CheckBox:
	return _beside


func elsewhere_choice() -> CheckBox:
	return _elsewhere


func path_field() -> LineEdit:
	return _path


func save_button() -> Button:
	return _save


## What others will see of the link.
func who_text() -> String:
	return _who.text


func _refresh() -> void:
	if _store == null:
		return
	var project := _store.project_path()
	var beside := ReferencePlaces.copies_folder(project)
	_beside.text = tr("Beside the project: %s") % beside.get_file() if not beside.is_empty() else tr("Beside the project")
	_path.editable = _elsewhere.button_pressed
	_browse.disabled = not _elsewhere.button_pressed
	var unsaved := project.is_empty()
	_save.visible = unsaved and _beside.button_pressed
	if _beside.button_pressed:
		_who.text = (
			tr("The project has not been saved yet, so it has no folder to write to. Save it first.")
			if unsaved
			else tr("Others see it when they get the folder “%s” with the project file.") % beside.get_file()
		)
		get_ok_button().disabled = unsaved
	else:
		var chosen := _path.text.strip_edges()
		get_ok_button().disabled = not chosen.is_absolute_path()
		_who.text = who_sees(chosen, project, _store.folders()) if chosen.is_absolute_path() else tr("Choose a folder.")
	_who.theme_type_variation = &"WarningLabel" if unsaved and _beside.button_pressed else &"HintLabel"


## Who else sees a file written to `folder_path`.
static func who_sees(folder_path: String, project: String, folders: Dictionary) -> String:
	var seen := ReferencePlaces.seen_from(folder_path.path_join("file"), project, folders)
	match String(seen["root"]):
		ReferencePlaces.ELSEWHERE:
			return TranslationServer.translate("This folder is outside the project's folder and in no named folder. Others have to show where the file is, with Locate.")
		ReferenceText.PROJECT_ROOT:
			return TranslationServer.translate("This folder is in the project's folder. Others see the file when they get the whole folder.")
	return TranslationServer.translate("This folder is in the named folder “%s”. Others see the file once they set that folder on their computer.") % String(seen["root"])


func _build() -> void:
	var column := VBoxContainer.new()
	column.add_theme_constant_override(&"separation", 8)
	add_child(column)
	_intro = _wrapped("Intro", &"")
	column.add_child(_intro)
	var group := ButtonGroup.new()
	_beside = CheckBox.new()
	_beside.name = "Beside"
	_beside.button_group = group
	column.add_child(_beside)
	var row := HBoxContainer.new()
	row.add_theme_constant_override(&"separation", 6)
	column.add_child(row)
	_elsewhere = CheckBox.new()
	_elsewhere.name = "Elsewhere"
	_elsewhere.text = tr("Another folder")
	_elsewhere.button_group = group
	row.add_child(_elsewhere)
	_path = LineEdit.new()
	_path.name = "Folder"
	_path.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_path.placeholder_text = tr("The full path of a folder")
	_path.text_changed.connect(func(_text: String) -> void: _refresh())
	row.add_child(_path)
	_browse = Button.new()
	_browse.name = "Choose"
	_browse.text = tr("Choose…")
	_browse.pressed.connect(_on_browse_pressed)
	row.add_child(_browse)
	for choice: CheckBox in [_beside, _elsewhere]:
		choice.toggled.connect(func(_on: bool) -> void: _refresh())
	_who = _wrapped("Who", &"HintLabel")
	column.add_child(_who)
	_save = Button.new()
	_save.name = "SaveFirst"
	_save.text = tr("Save the project…")
	_save.size_flags_horizontal = Control.SIZE_SHRINK_BEGIN
	_save.pressed.connect(save_requested.emit)
	column.add_child(_save)


func _on_browse_pressed() -> void:
	if _folder_dialog == null:
		_folder_dialog = FileDialog.new()
		_folder_dialog.name = "FolderDialog"
		_folder_dialog.access = FileDialog.ACCESS_FILESYSTEM
		_folder_dialog.file_mode = FileDialog.FILE_MODE_OPEN_DIR
		_folder_dialog.title = tr("The folder for the linked files")
		_folder_dialog.dir_selected.connect(func(path: String) -> void:
			_path.text = path
			_refresh())
		add_child(_folder_dialog)
	var project := _store.project_path()
	if not project.is_empty():
		_folder_dialog.current_dir = project.replace("\\", "/").get_base_dir()
	_folder_dialog.popup_centered_ratio(0.6)


func _wrapped(node_name: String, variation: StringName) -> Label:
	var label := Label.new()
	label.name = node_name
	label.theme_type_variation = variation
	label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	label.custom_minimum_size = Vector2(WIDTH_PX - 32, 0)
	return label

class_name ReferenceRootsBox
extends VBoxContainer
## The named folders in the settings (T-312, ADR 0032 point 4): each name links may use, such as "projectdata" for a network drive, with
## its folder on this computer. The places stay on this computer; a project file holds only the names. A name that a link of the open
## project uses and that has no folder here is listed with an empty field, so it can be set at once.

var _store: ReferenceStore
var _rows: VBoxContainer
var _refusal: Label
var _new_name: LineEdit
var _add: Button
var _folder_dialog: FileDialog
var _asked := ""


func _init() -> void:
	name = "NamedFolders"
	add_theme_constant_override(&"separation", 8)
	var heading := Label.new()
	heading.text = tr("Named folders (this computer)")
	heading.theme_type_variation = &"PanelTitle"
	add_child(heading)
	add_child(_wrapped("Hint", &"HintLabel",
		tr("A linked file in one of these folders is known in the project by the folder's name. Everyone in the team uses the same name and sets their own place for it, for example a network drive.")))
	_rows = VBoxContainer.new()
	_rows.name = "Rows"
	_rows.add_theme_constant_override(&"separation", 4)
	add_child(_rows)
	var row := HBoxContainer.new()
	row.add_theme_constant_override(&"separation", 8)
	add_child(row)
	_new_name = LineEdit.new()
	_new_name.name = "NewName"
	_new_name.placeholder_text = tr("New name, such as projectdata")
	_new_name.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_new_name.keep_editing_on_text_submit = true
	_new_name.text_submitted.connect(func(_text: String) -> void: add_named())
	row.add_child(_new_name)
	_add = Button.new()
	_add.name = "Add"
	_add.text = tr("Add a folder…")
	_add.pressed.connect(add_named)
	row.add_child(_add)
	_refusal = _wrapped("Refusal", &"ErrorLabel", "")
	_refusal.visible = false
	add_child(_refusal)


func bind(store: ReferenceStore) -> void:
	_store = store
	_store.changed.connect(_show)
	_show()


## Coroutine: reads the folders again, when the settings open.
func refresh() -> void:
	_say("")
	if _store != null:
		await _store.read_roots()


func new_name_field() -> LineEdit:
	return _new_name


func add_button() -> Button:
	return _add


func refusal_text() -> String:
	return _refusal.text


## The rows, each named after its folder's name, with "Folder", "Choose" and "Forget" in it.
func rows() -> Array[Node]:
	return _rows.get_children()


## Asks for the folder of the typed new name; a name that cannot be used is refused at the field.
func add_named() -> void:
	var typed := _new_name.text.strip_edges()
	if not ReferencePlaces.is_root_name(typed):
		_say(tr("A name has 1 to 40 small letters, digits, “-” or “_”, begins with a letter, and is not “project”."))
		return
	_say("")
	ask_folder(typed)


## Opens the folder choice for the named folder `root`.
func ask_folder(root: String) -> void:
	_asked = root
	if _folder_dialog == null:
		_folder_dialog = FileDialog.new()
		_folder_dialog.name = "FolderDialog"
		_folder_dialog.access = FileDialog.ACCESS_FILESYSTEM
		_folder_dialog.file_mode = FileDialog.FILE_MODE_OPEN_DIR
		_folder_dialog.use_native_dialog = true
		_folder_dialog.dir_selected.connect(func(path: String) -> void: set_folder(_asked, path))
		add_child(_folder_dialog)
	_folder_dialog.title = tr("The folder of “%s” on this computer") % root
	_folder_dialog.popup_centered_ratio(0.6)


## Coroutine: gives `root` its folder, or forgets it when `folder` is "".
func set_folder(root: String, folder: String) -> void:
	var done := await _store.set_root(root, folder.strip_edges())
	if not bool(done["ok"]):
		_say(String(done["note"]))
		return
	_say("")
	if _new_name.text.strip_edges() == root:
		_new_name.text = ""


func _show() -> void:
	for child in _rows.get_children():
		_rows.remove_child(child)
		child.queue_free()
	var folders := _store.folders()
	var known := _store.roots()
	if known.is_empty():
		_rows.add_child(_wrapped("None", &"HintLabel", tr("No named folder yet.")))
	for entry in known:
		var root := String(entry["name"])
		var row := HBoxContainer.new()
		row.name = root
		row.add_theme_constant_override(&"separation", 8)
		var caption := Label.new()
		caption.text = root
		caption.tooltip_text = root
		caption.mouse_filter = Control.MOUSE_FILTER_PASS
		caption.clip_text = true
		caption.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
		caption.custom_minimum_size = Vector2(130, 0)
		row.add_child(caption)
		var field := LineEdit.new()
		field.name = "Folder"
		field.text = String(folders.get(root, ""))
		field.tooltip_text = field.text
		field.placeholder_text = tr("Not set on this computer")
		field.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		field.text_submitted.connect(func(text: String) -> void: set_folder(root, text))
		row.add_child(field)
		row.add_child(_button("Choose", tr("Choose…"), ask_folder.bind(root)))
		var forget := _button("Forget", tr("Forget"), set_folder.bind(root, ""))
		forget.tooltip_text = tr("Forgets the place on this computer. No file and no project is changed.")
		forget.disabled = field.text.is_empty()
		row.add_child(forget)
		_rows.add_child(row)


func _say(sentence: String) -> void:
	_refusal.text = sentence
	_refusal.visible = not sentence.is_empty()


static func _button(node_name: String, text: String, pressed: Callable) -> Button:
	var button := Button.new()
	button.name = node_name
	button.text = text
	button.pressed.connect(pressed)
	return button


static func _wrapped(node_name: String, variation: StringName, text: String) -> Label:
	var label := Label.new()
	label.name = node_name
	label.text = text
	label.theme_type_variation = variation
	label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	label.custom_minimum_size = Vector2(520.0, 0.0)
	return label
